"""Exercise a frozen candidate on development captures without activating it or reading test."""

import argparse
import json
from collections import Counter
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from PIL import Image

from ekyc.capture.card import ingest_card
from ekyc.capture.rejection import CaptureRejected
from ekyc.checks.document.document_type import DocumentType
from ekyc.checks.document.type_dataset import load_development
from ekyc.checks.document.type_features import prepare_input
from ekyc.checks.document.type_release import verify_release
from ekyc.checks.person.faces import onnx_session
from ekyc.checks.pinned import PinnedModel
from ekyc.contracts.capture import CardSide
from ekyc.io import file_sha256, write_once
from ekyc.policy.thresholds import load_thresholds
from ekyc.service.admission import assess_card
from ekyc.storage.store import ImageStore
from ekyc.timing import Timer


def evaluate(
    run_dir: Path, freeze_sha256: str, development: Path, demos: Path, out: Path
) -> None:
    release = verify_release(run_dir, freeze_sha256=freeze_sha256)
    model_id, run = release.run.split("/")
    if run_dir.name != run or run_dir.parent.name != model_id:
        raise ValueError("use the installed weights/<model>/<run> directory")
    weights = run_dir.parent.parent
    manifest = json.loads((run_dir / "manifest.json").read_text())
    if file_sha256(development / "development.csv") != manifest["manifest_sha256"]:
        raise ValueError(
            "canary development data differs from the frozen training split"
        )
    candidate = PinnedModel(
        model_id,
        run,
        "model.onnx",
        release.files["model.onnx"],
        onnx_session,
        root=weights,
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
    _, rows = load_development(development / "development.csv", development)
    with np.load(run_dir / "validation.npz", allow_pickle=False) as archive:
        probabilities = archive["probabilities"].copy()
    session = candidate.get(Timer())
    parity_errors = []
    for index in np.linspace(0, len(rows) - 1, 12, dtype=int):
        with Image.open(development / rows[index]["path"]) as image:
            blob = prepare_input(image.convert("RGB"))[None]
        actual = session.run(None, {session.get_inputs()[0].name: blob})[0][0]
        parity_errors.append(float(np.abs(actual - probabilities[index]).max()))
    parity_passed = max(parity_errors) <= 1e-4

    counts: Counter[str] = Counter()
    misses = []
    validation_routing: Counter[str] = Counter()
    quality_reasons: Counter[str] = Counter()
    low_confidence_quality_blocked = 0
    confident_misroutes = 0
    classifier_miss_routing: list[dict[str, str | bool]] = []
    probes: dict[str, dict[str, str | bool]] = {}
    with TemporaryDirectory() as temporary:
        store = ImageStore(Path(temporary), "synthetic-doc1-release-canary")
        check = DocumentType(model=candidate, store=lambda: store)
        ready_front: Path | None = None
        # Override only the model factory inside this isolated evaluation process.
        # The real upload admission function, quality gate and candidate check run unchanged.
        with patch("ekyc.service.admission.DocumentType", return_value=check):
            for path in sorted(demos.rglob("*.jpg")):
                if path.stem not in {"front", "back"}:
                    continue
                side: CardSide = "front" if path.stem == "front" else "back"
                try:
                    card = ingest_card(store, path.read_bytes(), side)
                except CaptureRejected as error:
                    counts[f"{side}:upload_rejected"] += 1
                    misses.append(
                        {
                            "sample": str(path.parent.relative_to(demos)),
                            "side": side,
                            "action": "upload_rejected",
                            "code": error.code,
                        }
                    )
                    continue
                result = assess_card(card, store, thresholds)
                counts[f"{side}:{result.action}"] += 1
                if result.action == "ready" and side == "front" and ready_front is None:
                    ready_front = path
                if result.action != "ready":
                    misses.append(
                        {
                            "sample": str(path.parent.relative_to(demos)),
                            "side": side,
                            "action": result.action,
                            "code": result.code,
                        }
                    )
            uncertain_rows = np.flatnonzero(
                probabilities.astype(np.float64).max(1) < release.threshold
            )
            for index, row in enumerate(rows):
                side = "back" if row["label"] == "specimen_back" else "front"
                low_confidence = index in uncertain_rows
                try:
                    card = ingest_card(
                        store, (development / row["path"]).read_bytes(), side
                    )
                except CaptureRejected:
                    validation_routing[f"{row['label']}:upload_rejected"] += 1
                    if row["label"] == "other_document":
                        counts["development_negative:upload_rejected"] += 1
                    if low_confidence:
                        counts["development_uncertain:upload_rejected"] += 1
                    continue
                result = assess_card(card, store, thresholds)
                validation_routing[f"{row['label']}:{result.action}"] += 1
                if result.document is None:
                    quality_reasons[result.code] += 1
                if row["label"] == "other_document":
                    counts[f"development_negative:{result.action}"] += 1
                elif result.document is not None and result.document.status == "fail":
                    confident_misroutes += 1
                if low_confidence:
                    counts[f"development_uncertain:{result.action}"] += 1
                    if result.document is None and result.quality.status != "pass":
                        low_confidence_quality_blocked += 1
                if (
                    manifest["classes"][int(probabilities[index].argmax())]
                    != row["label"]
                ):
                    classifier_miss_routing.append(
                        {
                            "path": row["path"],
                            "profile": row["profile"],
                            "action": result.action,
                            "code": result.code,
                            "document_executed": result.document is not None,
                        }
                    )
            if ready_front is not None:
                card = ingest_card(store, ready_front.read_bytes(), "back")
                wrong_side = assess_card(card, store, thresholds)
                probes["wrong_side"] = {
                    "action": wrong_side.action,
                    "code": wrong_side.code,
                }
                with patch.object(
                    session,
                    "run",
                    return_value=[np.array([[0.34, 0.33, 0.33]], dtype=np.float32)],
                ):
                    card = ingest_card(store, ready_front.read_bytes(), "front")
                    controlled = assess_card(card, store, thresholds)
                    probes["controlled_uncertainty"] = {
                        "action": controlled.action,
                        "code": controlled.code,
                        "fault_injected": True,
                    }
                buffer = BytesIO()
                Image.new("RGB", (1200, 800), "#dedede").save(buffer, format="PNG")
                empty_frame = ingest_card(store, buffer.getvalue(), "front")
                quality_result = assess_card(empty_frame, store, thresholds)
                probes["empty_frame"] = {
                    "action": quality_result.action,
                    "code": quality_result.code,
                    "document_check_blocked": quality_result.document is None,
                }
        if ready_front is not None:
            missing = PinnedModel(
                model_id,
                run,
                "model.onnx",
                release.files["model.onnx"],
                onnx_session,
                root=Path(temporary) / "missing-weights",
            )
            unavailable = DocumentType(model=missing, store=lambda: store)
            with patch("ekyc.service.admission.DocumentType", return_value=unavailable):
                card = ingest_card(store, ready_front.read_bytes(), "front")
                result = assess_card(card, store, thresholds)
                probes["missing_model"] = {"action": result.action, "code": result.code}
    passed = (
        parity_passed
        and bool(counts["front:ready"])
        and bool(counts["back:ready"])
        and not misses
        and counts["development_negative:ready"] == 0
        and counts["development_negative:unsupported"] > 0
        and counts["development_uncertain:ready"] == 0
        and counts["development_uncertain:unsupported"] == 0
        and counts["development_uncertain:unavailable"] == 0
        and sum(validation_routing.values()) == len(rows)
        and confident_misroutes == 0
        and low_confidence_quality_blocked
        + counts["development_uncertain:uncertain"]
        + counts["development_uncertain:upload_rejected"]
        == len(uncertain_rows)
        and probes.get("controlled_uncertainty")
        == {"action": "uncertain", "code": "DOCUMENT_UNCERTAIN", "fault_injected": True}
        and probes.get("wrong_side")
        == {"action": "retake", "code": "WRONG_DOCUMENT_SIDE"}
        and probes.get("empty_frame", {}).get("action") == "retake"
        and probes.get("empty_frame", {}).get("document_check_blocked") is True
        and probes.get("missing_model")
        == {"action": "unavailable", "code": "MODEL_MISSING"}
    )
    report = {
        "run": release.run,
        "freeze_sha256": freeze_sha256,
        "threshold": release.threshold,
        "split": "development only",
        "independent_test_read": False,
        "counts": dict(counts),
        "development_demo_misses": misses,
        "validation_routing": dict(validation_routing),
        "validation_quality_reasons": dict(quality_reasons),
        "low_confidence_quality_blocked": low_confidence_quality_blocked,
        "classifier_miss_admission": classifier_miss_routing,
        "validation_confident_misroutes": confident_misroutes,
        "probes": probes,
        "local_cpu_parity": {
            "cases": len(parity_errors),
            "max_abs": max(parity_errors),
            "passed": parity_passed,
        },
        "passed": passed,
        "scope": "Existing development demos and validation rows; not independent accuracy or deployed performance.",
    }
    write_once(out, json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))  # noqa: T201 -- canary CLI
    if not passed:
        raise SystemExit(
            "Candidate canary failed; preserve the result and keep the active release"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--development-root", type=Path, required=True)
    parser.add_argument("--demo-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    evaluate(
        args.run_dir,
        args.freeze_sha256,
        args.development_root,
        args.demo_root,
        args.out,
    )
