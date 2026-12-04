"""Development or once-only held-out quality/routing measurement with frozen DOC-1/r03."""

import argparse
import csv
import json
import shutil
import time
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

import cv2
import numpy as np
import yaml

from ekyc.capture.card import ingest_card
from ekyc.capture.rejection import CaptureRejected
from ekyc.checks.document.document_type import DocumentType
from ekyc.checks.document.type_release import verify_release
from ekyc.checks.person.faces import onnx_session
from ekyc.checks.pinned import PinnedModel
from ekyc.contracts.capture import CardSide
from ekyc.eval.metrics import bootstrap_document_rows
from ekyc.io import file_sha256, write_once
from ekyc.policy.thresholds import load_thresholds
from ekyc.registry import read_sealed, require_active_for_test
from ekyc.service.admission import assess_card
from ekyc.storage.store import ImageStore

ROOT = Path(__file__).resolve().parents[2]


def categories(row: dict[str, Any]) -> dict[str, bool]:
    own = row["label"] != "other_document"
    invalid = row["capture_validity"] == "retake"
    bad = invalid or row["supported_quality"] == "retake"
    return {
        "clean_supported": own and not bad,
        "clear_unsupported": not own and not invalid,
        "degraded_supported": own and bad,
        "generic_invalid": invalid,
        "unsupported": not own,
        "all": True,
    }


def rates(records: list[dict[str, Any]]) -> dict[str, Any]:
    definitions = {
        "clean_supported_ready": ("clean_supported", "ready"),
        "clear_unsupported_route": ("clear_unsupported", "unsupported"),
        "degraded_supported_retake": ("degraded_supported", "retake"),
        "generic_invalid_retake": ("generic_invalid", "retake"),
        "unsupported_false_ready": ("unsupported", "ready"),
        "degraded_supported_ready": ("degraded_supported", "ready"),
        "technical_error": ("all", "unavailable"),
    }
    result = {}
    for name, (subset, action) in definitions.items():
        selected = [r for r in records if r["categories"][subset]]
        n = sum(r["action"] == action for r in selected)
        d = len(selected)
        result[name] = {"numerator": n, "denominator": d, "rate": n / d if d else None}
    return result


def measure(data_root: Path, out: Path, flow_freeze: Path | None) -> None:
    cv2.setNumThreads(1)
    data_root = data_root.resolve()
    out = out.resolve()
    lock = json.loads((data_root / "dataset.json").read_text())
    if file_sha256(data_root / "manifest.csv") != lock["manifest_sha256"]:
        raise ValueError("quality manifest mismatch")
    plan_path = ROOT / "data/manifests/document-quality-v5-plan.json"
    plan = json.loads(plan_path.read_text())
    if lock["plan_sha256"] != file_sha256(plan_path):
        raise ValueError("quality plan changed")
    if lock["role"] == "holdout":
        if flow_freeze is None:
            raise ValueError("holdout requires frozen flow")
        frozen = json.loads(flow_freeze.read_text())
        if lock["holdout_flow_freeze_sha256"] != file_sha256(flow_freeze):
            raise ValueError("holdout was not built against this freeze")
        for name, sha in frozen["source_sha256"].items():
            if file_sha256(ROOT / name) != sha:
                raise ValueError("frozen flow source changed")
    protected = json.loads(
        (ROOT / "data/generated/quality-v5-protected-classifier.json").read_text()
    )
    for name, sha in protected["files"].items():
        if file_sha256(ROOT / name) != sha:
            raise ValueError("frozen classifier changed")
    release = verify_release(
        ROOT / "data/weights/DOC-1/r03",
        freeze_sha256=plan["frozen_classifier"]["freeze_sha256"],
    )
    assert (
        release.threshold == 0.902
        and release.temperature == plan["frozen_classifier"]["temperature"]
    )
    candidate = PinnedModel(
        "DOC-1",
        "r03",
        "model.onnx",
        release.files["model.onnx"],
        onnx_session,
        root=ROOT / "data/weights",
    )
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
    out.mkdir(parents=True, exist_ok=False)
    protocol = {
        "dataset": lock,
        "model": plan["frozen_classifier"],
        "flow_freeze_sha256": file_sha256(flow_freeze) if flow_freeze else None,
        "quality_threshold": thresholds.checks["quality_gate"].threshold,
        "capture_threshold": thresholds.checks["capture_quality"].threshold,
        "label_basis": plan["label_audit"],
        "acceptance_budgets": plan["acceptance_budgets"],
        "evaluation_sha256": file_sha256(Path(__file__)),
    }
    source_names = [
        "backend/ekyc/checks/document/quality.py",
        "backend/ekyc/checks/document/capture_quality.py",
        "backend/ekyc/service/admission.py",
        "backend/ekyc/service/onboarding.py",
        "backend/ekyc/policy/engine.py",
        "eval/l1/document_quality.py",
        "data/build_document_quality.py",
    ]
    protocol["source_sha256"] = {
        name: file_sha256(ROOT / name) for name in source_names
    }
    for name in source_names:
        target = out / "source-snapshot" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    write_once(out / "protocol.json", json.dumps(protocol, indent=2) + "\n")
    if lock["role"] == "holdout":
        assert flow_freeze is not None
        if thresholds.model_dump(mode="json") != frozen["effective_thresholds"]:
            raise ValueError(
                "effective quality/model configuration differs from freeze"
            )
        registry = out / "evaluation-models.yaml"
        write_once(
            registry,
            yaml.safe_dump(
                {
                    "DOC-1": {
                        "run": "r03",
                        "stage": "active",
                        "files": {"model.onnx": release.files["model.onnx"]},
                    }
                }
            ),
        )
        require_active_for_test("DOC-1", "r03", path=registry)
        write_once(
            out / "input-access.json",
            json.dumps(
                {
                    "role": "holdout",
                    "data_manifest_sha256": lock["manifest_sha256"],
                    "flow_freeze_sha256": file_sha256(flow_freeze),
                    "registry_sha256": file_sha256(registry),
                    "model": plan["frozen_classifier"],
                },
                indent=2,
            )
            + "\n",
        )
    with (data_root / "manifest.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != lock["count"]:
        raise ValueError("quality row count mismatch")
    for row in rows:
        image = (data_root / row["path"]).resolve()
        if not image.is_relative_to(data_root) or file_sha256(image) != row["sha256"]:
            raise ValueError("quality asset mismatch")
    records: list[dict[str, Any]] = []
    start = time.monotonic()
    with (
        TemporaryDirectory() as temporary,
        (out / "observations.jsonl").open("x") as journal,
    ):
        store = ImageStore(Path(temporary), "synthetic-quality-routing-evaluation")
        check = DocumentType(model=candidate, store=lambda: store)
        with patch("ekyc.service.admission.DocumentType", return_value=check):
            for index, row in enumerate(rows):
                side: CardSide = "back" if row["label"] == "specimen_back" else "front"
                try:
                    card = ingest_card(
                        store, (data_root / row["path"]).read_bytes(), side
                    )
                    result = assess_card(card, store, thresholds)
                    action, code = result.action, result.code
                    quality_stage = result.quality.check
                    quality_evidence = result.quality.evidence
                    document = (
                        result.document.model_dump(mode="json")
                        if result.document
                        else None
                    )
                except CaptureRejected as error:
                    action, code, quality_stage, quality_evidence, document = (
                        "retake",
                        error.code,
                        "upload",
                        {},
                        None,
                    )
                record = {
                    **row,
                    "categories": categories(row),
                    "action": action,
                    "code": code,
                    "quality_stage": quality_stage,
                    "quality_evidence": quality_evidence,
                    "document": document,
                }
                journal.write(json.dumps(record) + "\n")
                journal.flush()
                records.append(record)
                if (index + 1) % 100 == 0:
                    print(  # noqa: T201 -- evaluation progress and result output
                        json.dumps(
                            {
                                "role": lock["role"],
                                "measured": index + 1,
                                "total": len(rows),
                            }
                        ),
                        flush=True,
                    )
    point = rates(records)
    draws: dict[str, list[float]] = {name: [] for name in point}
    for indices in bootstrap_document_rows(
        [r["group"] for r in records],
        seed=plan["uncertainty"]["seed"],
        resamples=plan["uncertainty"]["resamples"],
    ):
        values = rates([records[int(i)] for i in indices])
        for name, value in values.items():
            if value["rate"] is not None:
                draws[name].append(value["rate"])
    metrics = {
        name: {
            **value,
            "ci95": np.quantile(draws[name], [0.025, 0.975]).tolist()
            if draws[name]
            else None,
        }
        for name, value in point.items()
    }
    aliases = {
        "clean_supported_ready_min": "clean_supported_ready",
        "clear_unsupported_route_min": "clear_unsupported_route",
        "degraded_supported_retake_min": "degraded_supported_retake",
        "generic_invalid_retake_min": "generic_invalid_retake",
        "unsupported_false_ready_max_count": "unsupported_false_ready",
        "degraded_supported_ready_max_count": "degraded_supported_ready",
        "technical_error_max_count": "technical_error",
    }
    gates = {}
    for name, budget in plan["acceptance_budgets"].items():
        metric = point[aliases[name]]
        gates[name] = (
            metric["numerator"] <= budget
            if name.endswith("max_count")
            else metric["rate"] is not None and metric["rate"] >= budget
        )
    for name, sha in protected["files"].items():
        if file_sha256(ROOT / name) != sha:
            raise ValueError("classifier changed during quality evaluation")
    report = {
        "version": plan["version"],
        "role": lock["role"],
        "count": len(records),
        "groups": len({r["group"] for r in records}),
        "model": plan["frozen_classifier"],
        "metrics": metrics,
        "acceptance": gates,
        "acceptance_passed": all(gates.values()),
        "actions": dict(Counter(r["action"] for r in records)),
        "stage_codes": dict(
            Counter(r["quality_stage"] + ":" + r["code"] for r in records)
        ),
        "by_profile": {
            profile: rates([r for r in records if r["profile"] == profile])
            for profile in sorted({r["profile"] for r in records})
        },
        "mismatches": [r for r in records if r["action"] != r["expected_action"]],
        "seconds": time.monotonic() - start,
        "classifier_unchanged": True,
        "data_manifest_sha256": lock["manifest_sha256"],
        "observations_sha256": file_sha256(out / "observations.jsonl"),
        "limitations": [
            "Synthetic/reference-derived quality truth with assistant visual review; no human or actual-device validation.",
            "Same supported layout and related generators; group/portrait/source-byte disjointness is not full generator independence.",
            "Zero-event bootstrap intervals do not establish zero population risk.",
        ],
    }
    if lock["role"] == "holdout":
        sealed = out / "quality-v5-r03.sealed.json"
        write_once(sealed, json.dumps(report, indent=2) + "\n")
        report = read_sealed("DOC-1", "r03", sealed, path=registry)
    write_once(out / "published.json", json.dumps(report, indent=2) + "\n")
    print(  # noqa: T201 -- evaluation progress and result output
        json.dumps(
            {
                "completed": True,
                "role": lock["role"],
                "count": len(records),
                "metrics": metrics,
                "acceptance": gates,
                "result": str(out / "published.json"),
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--flow-freeze", type=Path)
    args = parser.parse_args()
    measure(args.data_root, args.out, args.flow_freeze)
