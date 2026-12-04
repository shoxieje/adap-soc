"""One controlled independent DOC-1 test run; model, calibration and serving pins never change."""

import argparse
import hashlib
import importlib.metadata
import io
import json
import platform
import time
import zipfile
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

import cv2
import numpy as np
import yaml
from PIL import Image

from ekyc.capture.card import ingest_card
from ekyc.capture.rejection import CaptureRejected
from ekyc.checks.document.document_type import DocumentType, classify_document
from ekyc.checks.document.type_evaluation import (
    Observation,
    document_summary,
    load_test_manifest,
)
from ekyc.checks.document.type_features import CLASSES, prepare_input
from ekyc.checks.document.type_release import verify_release
from ekyc.checks.person.faces import onnx_session
from ekyc.checks.pinned import PinnedModel
from ekyc.contracts.capture import CardSide
from ekyc.io import file_sha256, write_once
from ekyc.policy.thresholds import load_thresholds
from ekyc.registry import MODELS_REGISTRY, load_registry, read_sealed
from ekyc.service.admission import assess_card
from ekyc.storage.store import ImageStore
from ekyc.timing import Timer

ROOT = Path(__file__).resolve().parents[2]
SEED = 20261204
RESAMPLES = 1000


def run(
    run_dir: Path,
    archive: Path,
    lock_path: Path,
    out: Path,
    freeze_sha256: str,
    archive_sha256: str,
) -> None:
    run_dir, archive, lock_path, out = (
        p.resolve() for p in (run_dir, archive, lock_path, out)
    )
    release = verify_release(run_dir, freeze_sha256=freeze_sha256)
    model_id, version = release.run.split("/")
    if run_dir.name != version or run_dir.parent.name != model_id:
        raise ValueError("use the installed weights/<model>/<run> directory")
    entry = load_registry()[model_id]
    if entry.candidates.get(version) != release.files:
        raise ValueError("test nominee is not the hash-pinned frozen candidate")
    if archive.stat().st_size != 88848505 or file_sha256(archive) != archive_sha256:
        raise ValueError("frozen test archive mismatch")
    lock = json.loads(lock_path.read_text())
    if lock["version"] != "document-type-v4" or lock["audit"]["counts"]["test"] != 800:
        raise ValueError("expected the frozen 800-image v4 independent test")
    thresholds_path = ROOT / "backend/ekyc/policy/thresholds.yaml"
    protected = {
        str(MODELS_REGISTRY): file_sha256(MODELS_REGISTRY),
        str(thresholds_path): file_sha256(thresholds_path),
        **{str(run_dir / name): sha for name, sha in release.files.items()},
    }
    thresholds = load_thresholds()
    thresholds = thresholds.model_copy(
        update={
            "checks": {
                **thresholds.checks,
                "document_type": thresholds.checks["document_type"].model_copy(
                    update={"threshold": release.threshold}
                ),
            }
        }
    )
    cv2.setNumThreads(1)
    candidate = PinnedModel(
        model_id,
        version,
        "model.onnx",
        release.files["model.onnx"],
        onnx_session,
        root=run_dir.parent.parent,
    )
    session = candidate.get(Timer())
    sources = [
        Path(__file__),
        ROOT / "backend/ekyc/checks/document/type_evaluation.py",
        ROOT / "backend/ekyc/eval/metrics.py",
        ROOT / "backend/ekyc/checks/document/document_type.py",
        ROOT / "backend/ekyc/checks/document/type_features.py",
        ROOT / "backend/ekyc/checks/document/type_dataset.py",
        ROOT / "backend/ekyc/checks/document/card_detect.py",
        ROOT / "backend/ekyc/checks/document/forgery_features.py",
        ROOT / "backend/ekyc/checks/document/quality.py",
        ROOT / "backend/ekyc/service/admission.py",
        ROOT / "backend/ekyc/capture/images.py",
        ROOT / "backend/ekyc/capture/card.py",
        ROOT / "backend/ekyc/registry.py",
    ]
    protected.update({str(p): file_sha256(p) for p in sources})
    protected[str(lock_path)] = file_sha256(lock_path)
    protocol = {
        "run": release.run,
        "created_utc": datetime.now(UTC).isoformat(),
        "freeze_sha256": freeze_sha256,
        "model_sha256": release.files["model.onnx"],
        "threshold": release.threshold,
        "temperature": release.temperature,
        "archive_sha256": archive_sha256,
        "dataset_lock_sha256": file_sha256(lock_path),
        "test_manifest_sha256": lock["test_manifest_sha256"],
        "expected_test_rows": 800,
        "primary_cohort": "quality=pass (740 nominally usable images); challenges reported separately",
        "cohorts": [
            "all",
            "nominal_usable",
            "quality_challenges",
            "every source",
            "every family",
            "every profile",
            "every class",
        ],
        "metrics": "top1/confusion; decisive coverage/errors; unsupported false support (either side); wrong side; false unsupported; quality/admission routing",
        "bootstrap": {
            "method": "unstratified whole-document groups through the shared harness",
            "resamples": RESAMPLES,
            "seed": SEED,
            "level": 0.95,
            "limitation": "A zero-error percentile interval is not a population error upper bound; undefined denominators are null.",
        },
        "measurement": "Each image: isolated classifier plus real quality-first admission using the same frozen model; at most two inference calls. No fitting or selection.",
        "nomination": "isolated evaluation registry only; configured serving registry and thresholds stay unchanged",
        "automatic_promotion": False,
        "source_sha256": {str(p.relative_to(ROOT)): file_sha256(p) for p in sources},
        "protected_files": {
            str(Path(p).relative_to(ROOT)): sha for p, sha in protected.items()
        },
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "libraries": {
                name: importlib.metadata.version(name)
                for name in [
                    "numpy",
                    "Pillow",
                    "opencv-python-headless",
                    "onnxruntime",
                    "pydantic",
                ]
            },
        },
    }
    out.mkdir(
        parents=True, exist_ok=False
    )  # One access/run; never overwrite or silently re-evaluate.
    write_once(out / "protocol.json", json.dumps(protocol, indent=2) + "\n")
    eval_registry = out / "evaluation-models.yaml"
    write_once(
        eval_registry,
        yaml.safe_dump(
            {
                model_id: {
                    "run": version,
                    "stage": "active",
                    "files": {"model.onnx": release.files["model.onnx"]},
                }
            },
            sort_keys=False,
        ),
    )
    write_once(
        out / "evaluation-thresholds.yaml",
        yaml.safe_dump(thresholds.model_dump(mode="json"), sort_keys=False),
    )
    write_once(
        out / "input-access.json",
        json.dumps(
            {
                "run": release.run,
                "protocol_sha256": file_sha256(out / "protocol.json"),
                "archive_sha256": archive_sha256,
                "evaluation_registry_sha256": file_sha256(eval_registry),
                "access_started_utc": datetime.now(UTC).isoformat(),
            },
            indent=2,
        )
        + "\n",
    )
    rows = load_test_manifest(
        archive,
        archive_sha256=archive_sha256,
        lock=lock,
        registry=eval_registry,
        run=version,
    )
    if sum(r["quality"] == "pass" for r in rows) != 740:
        raise ValueError("frozen nominal/challenge partition differs")
    observations: list[Observation] = []
    records: list[dict[str, Any]] = []
    started = time.monotonic()
    with (
        zipfile.ZipFile(archive) as bundle,
        TemporaryDirectory() as temporary,
        (out / "observations.jsonl").open("x") as journal,
    ):
        # Check every asset before decoding/scoring any of them.
        for row in rows:
            if hashlib.sha256(bundle.read(row["path"])).hexdigest() != row["sha256"]:
                raise ValueError("frozen test asset mismatch")
        store = ImageStore(Path(temporary), "synthetic-doc1-independent-test")
        check = DocumentType(model=candidate, store=lambda: store)
        with patch("ekyc.service.admission.DocumentType", return_value=check):
            for index, row in enumerate(rows):
                data = bundle.read(row["path"])
                tick = time.monotonic()
                with Image.open(io.BytesIO(data)) as image:
                    blob = prepare_input(image.convert("RGB"))[None]
                probabilities = np.asarray(
                    session.run(None, {session.get_inputs()[0].name: blob})[0],
                    dtype=np.float32,
                ).reshape(-1)
                direct_ms = (time.monotonic() - tick) * 1000
                side: CardSide = "back" if row["label"] == "specimen_back" else "front"
                classifier_status, classifier_code = classify_document(
                    probabilities.tolist(), side, thresholds.checks["document_type"]
                )
                if classifier_status == "error":
                    raise ValueError(f"invalid frozen model output at test row {index}")
                quality_status: str
                try:
                    card = ingest_card(store, data, side)
                    admission = assess_card(card, store, thresholds)
                    action, code, quality_status = (
                        admission.action,
                        admission.code,
                        admission.quality.status,
                    )
                    document_ran = admission.document is not None
                    serving_label = (
                        admission.document.evidence[side]["label"]
                        if admission.document
                        else None
                    )
                    serving_confidence = (
                        admission.document.evidence[side]["confidence"]
                        if admission.document
                        else None
                    )
                    quality_code = (
                        admission.quality.reasons[0]
                        if admission.quality.reasons
                        else "QUALITY_PASS"
                    )
                except CaptureRejected as error:
                    action, code, quality_status = (
                        "retake",
                        error.code,
                        "upload_rejected",
                    )
                    quality_code = error.code
                    document_ran = False
                    serving_label, serving_confidence = None, None
                observation = Observation(
                    CLASSES.index(row["label"]),
                    int(probabilities.argmax()),
                    float(probabilities.max()),
                    row["group"],
                    row["quality"],
                    quality_status,
                    action,
                )
                record = {
                    "path": row["path"],
                    "sha256": row["sha256"],
                    "source": row["source"],
                    "family": row["family"],
                    "profile": row["profile"],
                    "observation": asdict(observation),
                    "probabilities": probabilities.tolist(),
                    "classifier_status": classifier_status,
                    "classifier_code": classifier_code,
                    "admission_code": code,
                    "quality_code": quality_code,
                    "document_ran": document_ran,
                    "serving_label": serving_label,
                    "serving_confidence": serving_confidence,
                    "direct_classifier_ms": direct_ms,
                }
                journal.write(json.dumps(record) + "\n")
                journal.flush()
                observations.append(observation)
                records.append(record)
                if (index + 1) % 50 == 0:
                    print(  # noqa: T201 -- L1 progress/result output
                        json.dumps(
                            {"test_rows_measured": index + 1, "total": len(rows)}
                        ),
                        flush=True,
                    )
    raw: dict[str, object] = {
        "run": release.run,
        "split": "independent test",
        "protocol_sha256": file_sha256(out / "protocol.json"),
        "freeze_sha256": freeze_sha256,
        "model_sha256": release.files["model.onnx"],
        "threshold": release.threshold,
        "temperature": release.temperature,
        "test_archive_sha256": archive_sha256,
        "test_manifest_sha256": lock["test_manifest_sha256"],
        "count": len(rows),
        "measurement_seconds": time.monotonic() - started,
        "observations_sha256": file_sha256(out / "observations.jsonl"),
        "classes": list(CLASSES),
        "bootstrap": protocol["bootstrap"],
        "cohorts": {},
    }
    cohorts: dict[str, object] = {}
    selections = {
        "all": list(range(len(rows))),
        "nominal_usable": [i for i, r in enumerate(rows) if r["quality"] == "pass"],
        "quality_challenges": [
            i for i, r in enumerate(rows) if r["quality"] == "retake"
        ],
    }
    for axis in ("source", "family", "profile", "label"):
        for value in sorted({r[axis] for r in rows}):
            selections[f"{axis}:{value}"] = [
                i for i, r in enumerate(rows) if r[axis] == value
            ]
    for name, indices in selections.items():
        cohorts[name] = document_summary(
            [observations[i] for i in indices],
            threshold=release.threshold,
            seed=SEED,
            resamples=RESAMPLES,
        )
    raw["cohorts"] = cohorts
    raw["routing"] = dict(
        Counter(
            f"{r['observation']['quality_expected']}:{r['observation']['expected']}:{r['observation']['action']}"
            for r in records
        )
    )
    raw["quality_reasons"] = dict(
        Counter(
            str(r["quality_code"])
            for r in records
            if r["observation"]["quality_status"] != "pass"
        )
    )
    raw["misses"] = [
        r
        for r in records
        if r["observation"]["predicted"] != r["observation"]["expected"]
        or (
            r["observation"]["quality_expected"] == "retake"
            and r["observation"]["quality_status"] == "pass"
        )
        or (
            r["observation"]["quality_expected"] == "pass"
            and r["observation"]["quality_status"] != "pass"
        )
    ]
    raw["classifier_ms"] = {
        "median": float(np.median([r["direct_classifier_ms"] for r in records])),
        "p95": float(np.quantile([r["direct_classifier_ms"] for r in records], 0.95)),
        "scope": "warm local CPU preprocessing + direct inference, not deployed or total admission latency",
    }
    for path, expected in protected.items():
        if file_sha256(Path(path)) != expected:
            raise ValueError(
                "model, calibration or serving configuration changed during test"
            )
    if file_sha256(archive) != archive_sha256:
        raise ValueError("test archive changed during measurement")
    raw["protected_files_unchanged"] = True
    sealed = out / "doc1-r03-test.sealed.json"
    write_once(sealed, json.dumps(raw, indent=2) + "\n")
    opened = read_sealed(model_id, version, sealed, path=eval_registry)
    write_once(out / "published.json", json.dumps(opened, indent=2) + "\n")
    print(  # noqa: T201 -- L1 progress/result output
        json.dumps(
            {
                "completed": True,
                "run": release.run,
                "count": len(rows),
                "result": str(out / "published.json"),
                "model_and_threshold_unchanged": True,
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--dataset-lock", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--archive-sha256", required=True)
    args = parser.parse_args()
    run(
        args.run_dir,
        args.archive,
        args.dataset_lock,
        args.out,
        args.freeze_sha256,
        args.archive_sha256,
    )
