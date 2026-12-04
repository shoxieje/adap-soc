"""Verify and freeze DOC-1/r03 using development validation only; no test access."""

import argparse
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import cv2
import numpy as np
import onnx
import onnxruntime as ort
import torch
import torchvision
from PIL import Image
from safetensors.torch import load_file
from torch import nn

from ekyc.checks.document.type_dataset import load_development
from ekyc.checks.document.type_features import CLASSES, prepare_input
from ekyc.io import file_sha256, write_once

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("root", type=Path, help="extracted document-type-v4 package")
root = parser.parse_args().root
run = root / "runs/r03"
assert not (root / "data/images/test").exists()
assert not Path("/content/document-type-v4-test.sealed.zip").exists()
assert not (run / "freeze.json").exists(), (
    "A frozen result must never be recomputed in place"
)
manifest = json.loads((run / "manifest.json").read_text())
plan = json.loads((root / "run-control/r03/r03-plan.json").read_text())
assert manifest["test_read"] is False
assert manifest["epochs"] == plan["epochs"] == 12
assert manifest["manifest_sha256"] == plan["development_manifest_sha256"]
assert manifest["provenance"]["trainer_sha256"] == plan["trainer_sha256"]
assert manifest["provenance"]["package_sha256"] == plan["package_sha256"]
assert file_sha256(run / "model.onnx") == manifest["model_sha256"]
assert file_sha256(run / "model.safetensors") == manifest["safetensors_sha256"]
assert (
    manifest["best_epoch"]
    == min(manifest["history"], key=lambda h: h["val_loss"])["epoch"]
)
_, rows = load_development(root / "data/development.csv", root / "data")
with np.load(run / "validation.npz", allow_pickle=False) as archive:
    probabilities = archive["probabilities"].copy()
    target = archive["labels"].copy()
    groups = archive["groups"].copy()
    sources = archive["sources"].copy()
assert probabilities.shape == (656, 3)
assert np.array_equal(target, [CLASSES.index(row["label"]) for row in rows])
assert np.array_equal(groups, [row["group"] for row in rows])
assert np.array_equal(sources, [row["source"] for row in rows])
assert np.isfinite(probabilities).all()
threshold = manifest["threshold"]
predicted = probabilities.argmax(1)
confident = probabilities.astype(np.float64).max(1) >= threshold
assert int(confident.sum()) == manifest["val_confident"]
assert (
    int((confident & (predicted != target)).sum()) == manifest["val_confident_errors"]
)

cv2.setNumThreads(1)
torch.set_num_threads(2)
options = ort.SessionOptions()
options.intra_op_num_threads = 2
options.inter_op_num_threads = 1
onnx.checker.check_model(str(run / "model.onnx"))
session = ort.InferenceSession(
    str(run / "model.onnx"), sess_options=options, providers=["CPUExecutionProvider"]
)
assert session.get_inputs()[0].shape == [1, 3, 224, 320]
model = torchvision.models.efficientnet_b0(weights=None)
model.classifier[1] = nn.Linear(model.classifier[1].in_features, 3)
state = load_file(str(run / "model.safetensors"), device="cpu")
model.load_state_dict(state, strict=True)
model.eval()
best_state = load_file(
    str(run / f"checkpoint-epoch-{manifest['best_epoch']:02d}.safetensors"),
    device="cpu",
)
assert state.keys() == best_state.keys()
assert all(torch.equal(state[key], best_state[key]) for key in state)

onnx_probabilities = []
torch_onnx_errors = []
parity_indices = set(np.linspace(0, len(rows) - 1, 12, dtype=int).tolist())
for index, row in enumerate(rows):
    with Image.open(root / "data" / row["path"]) as opened:
        blob = prepare_input(opened.convert("RGB"))[None]
    output = session.run(None, {session.get_inputs()[0].name: blob})[0][0]
    assert output.shape == (3,) and np.isfinite(output).all()
    assert np.all((output >= 0) & (output <= 1))
    assert abs(float(output.sum()) - 1) < 1e-5
    onnx_probabilities.append(output)
    if index in parity_indices:
        with torch.no_grad():
            expected = torch.softmax(
                model(torch.from_numpy(blob)) / manifest["temperature"], 1
            ).numpy()[0]
        torch_onnx_errors.append(float(np.abs(expected - output).max()))
    if (index + 1) % 128 == 0:
        print(json.dumps({"validation_rows_verified": index + 1}), flush=True)  # noqa: T201 -- verification CLI
onnx_probabilities = np.asarray(onnx_probabilities)
max_abs = float(np.abs(onnx_probabilities - probabilities).max())
assert max_abs <= 1e-4, max_abs
assert max(torch_onnx_errors) <= 1e-4, torch_onnx_errors
assert np.array_equal(onnx_probabilities.argmax(1), predicted)
assert np.array_equal(
    onnx_probabilities.astype(np.float64).max(1) >= threshold, confident
)


def metrics(indices):
    truth, pred, selected = target[indices], predicted[indices], confident[indices]
    unsupported = truth == 2
    supported = ~unsupported
    return {
        "top1_accuracy": float((pred == truth).mean()),
        "confidence_coverage": float(selected.mean()),
        "confident_error_rate": float(
            (selected & (pred != truth)).sum() / max(selected.sum(), 1)
        ),
        "unsupported_false_support_rate": float(
            (selected & unsupported & (pred != 2)).sum() / max(unsupported.sum(), 1)
        ),
        "supported_wrong_side_rate": float(
            (selected & supported & (pred != 2) & (pred != truth)).sum()
            / max(supported.sum(), 1)
        ),
        "supported_false_unsupported_rate": float(
            (selected & supported & (pred == 2)).sum() / max(supported.sum(), 1)
        ),
    }


def breakdown(mask):
    return {
        "count": int(mask.sum()),
        "correct": int((mask & (predicted == target)).sum()),
        "confident": int((mask & confident).sum()),
        "confident_errors": int((mask & confident & (predicted != target)).sum()),
        "uncertain": int((mask & ~confident).sum()),
    }


unique_groups = np.unique(groups)
group_indices = [np.flatnonzero(groups == group) for group in unique_groups]
rng = np.random.default_rng(20261204)
bootstrap = []
for _ in range(2000):
    indices = np.concatenate(
        [
            group_indices[i]
            for i in rng.integers(0, len(group_indices), len(group_indices))
        ]
    )
    bootstrap.append(metrics(indices))
summary = metrics(np.arange(len(rows)))
report = {
    "run": "DOC-1/r03",
    "split": "val",
    "test_read": False,
    "count": len(rows),
    "document_groups": len(unique_groups),
    "classes": list(CLASSES),
    "temperature": manifest["temperature"],
    "threshold": threshold,
    "best_epoch": manifest["best_epoch"],
    "metrics": summary,
    "group_bootstrap": {
        "resamples": 2000,
        "seed": 20261204,
        "method": "whole document groups, unstratified, percentile 95%",
        "intervals": {
            name: np.quantile([r[name] for r in bootstrap], [0.025, 0.975]).tolist()
            for name in summary
        },
        "limitation": "Validation also selected epoch and operating point; intervals are descriptive. Zero-error bootstrap intervals do not establish a zero population error rate.",
    },
    "by_class": {name: breakdown(target == i) for i, name in enumerate(CLASSES)},
    "by_source": {
        str(source): breakdown(sources == source) for source in np.unique(sources)
    },
    "confusion": manifest["val_confusion"],
    "validation_misses": [
        {
            "path": row["path"],
            "group": row["group"],
            "source": row["source"],
            "expected": row["label"],
            "predicted": CLASSES[int(predicted[i])],
            "confidence": float(probabilities[i].max()),
            "confident": bool(confident[i]),
        }
        for i, row in enumerate(rows)
        if predicted[i] != target[i]
    ],
    "parity": {
        "validation_rows": len(rows),
        "onnx_vs_saved_validation_max_abs": max_abs,
        "cpu_torch_cases": len(torch_onnx_errors),
        "cpu_torch_vs_onnx_max_abs": max(torch_onnx_errors),
        "argmax_mismatches": 0,
        "confidence_routing_mismatches": 0,
        "best_checkpoint_state_identical": True,
    },
    "scope": "Own synthetic specimen layout only; validation selection is optimistic; no independent test or actual-device accuracy claim.",
}
write_once(run / "validation-verification.json", json.dumps(report, indent=2) + "\n")
write_once(run / "run-plan.json", (root / "run-control/r03/r03-plan.json").read_bytes())
with zipfile.ZipFile(run / "source.zip", "x") as archive:
    source_files = [
        (path, "source/" + str(path.relative_to(root / "source")))
        for path in sorted((root / "source").rglob("*.py"))
    ]
    source_files.extend(
        [
            (root / "source/source_manifest.json", "source/source_manifest.json"),
            (Path(__file__), "verify_r03.py"),
            (root / "requirements-colab.txt", "requirements-colab.txt"),
            (root / "SOURCES.md", "SOURCES.md"),
        ]
    )
    for path, name in source_files:
        info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
        archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
model_card = f"""# DOC-1/r03 model card

Status: frozen development result; requires review and registration before use.
Owner: M1 / Lead. Training date: 2026-12-04. Hardware: Tesla T4.

## Intended use

Recognize the project's own visibly watermarked specimen front/back versus other documents.
Run the server quality gate first. Unsupported and wrong-side predictions are recoverable
admission results, not forgery findings. Low confidence abstains; unavailable inference goes
to review. Deterministic policy and human reviewers remain responsible for decisions.

## Data and method

Document-type-v4: 2,572 train images and 656 validation images (176 validation document groups).
Synthetic supported layouts and public mock negatives only. The 800-image independent test
remained outside the runtime and has not been scored. Dataset/source SHA-256 lineage is in
run.json, manifest.json and run-plan.json. Source snapshot and source terms are in source.zip.

ImageNet EfficientNet-B0 initialization; first six feature blocks frozen. AdamW lr 0.001,
12 epochs, batch 32, CUDA FP16, seed 20261203. Epoch chosen by minimum validation cross-entropy;
temperature and confidence selected on validation by the frozen run plan. See run.json for
exact package versions, GPU and source hashes. Seeded cuDNN settings do not establish bitwise
reproducibility on another hardware/software stack.

## Validation selection results

| Measure | Value |
|---|---:|
| Selected epoch | {manifest["best_epoch"]} |
| Temperature | {manifest["temperature"]} |
| Confidence threshold | {threshold} |
| Top-1 accuracy | {summary["top1_accuracy"]:.6f} |
| Decisive coverage | {summary["confidence_coverage"]:.6f} |
| Confident errors | {manifest["val_confident_errors"]} |
| Confidence rule satisfied | {manifest["confidence_rule_satisfied"]} |

Full confusion, class/source breakdown, misses, grouped descriptive intervals and ONNX parity
are retained in validation-verification.json. Validation selected the model and operating
point, so these results are optimistic and are not independent-test accuracy. Zero observed
confident errors do not imply a zero population error rate.

## Limitations and operation

The supported captures are simulated; the model is not validated for actual citizen IDs,
held-out phones, broad unknown-document detection or production biometric onboarding. Card
identity recognition is separate from authenticity and cannot replace forgery checks.

The ONNX graph embeds temperature; apply the frozen confidence cutoff in deterministic policy.
Do not change it based on test results. Review model/threshold together. Candidate registration
must not change the active r02 service pin. Release/test access follows D-038; tests used for
fixes become development data and require a new holdout. Keep the r02 model and threshold for
rollback, restart workers after a pin change, and monitor model errors, uncertain/unsupported
rates and warm latency. No production alert thresholds or accuracy guarantees are inferred
from this synthetic run.

Best-epoch and final safetensors are trainable model states. They omit optimizer, AMP scaler
and RNG state and cannot resume this run exactly. A further fit is a new versioned run.
"""
write_once(run / "model-card.md", model_card)
files = [
    "model.onnx",
    "model.safetensors",
    "manifest.json",
    "run.json",
    "history.jsonl",
    "validation.npz",
    "validation-verification.json",
    "run-plan.json",
    "source.zip",
    "model-card.md",
]
freeze = {
    "schema_version": 1,
    "run": "DOC-1/r03",
    "frozen_utc": datetime.now(UTC).isoformat(),
    "stage": "frozen training result, pending registration and review",
    "classes": list(CLASSES),
    "temperature": manifest["temperature"],
    "threshold": threshold,
    "best_epoch": manifest["best_epoch"],
    "confidence_rule_satisfied": manifest["confidence_rule_satisfied"],
    "model_sha256": manifest["model_sha256"],
    "files": {name: file_sha256(run / name) for name in files},
    "run_plan_sha256": file_sha256(root / "run-control/r03/r03-plan.json"),
    "verifier_sha256": file_sha256(Path(__file__)),
    "independent_test_read": False,
    "automatic_promotion": False,
    "active_run": "DOC-1/r02",
}
write_once(run / "freeze.json", json.dumps(freeze, indent=2) + "\n")
print(json.dumps({"freeze": freeze, "validation": report}), flush=True)  # noqa: T201 -- verification CLI
