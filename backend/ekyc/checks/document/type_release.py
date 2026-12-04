"""Verify a frozen DOC-1 artifact against an externally recorded SHA-256.

This checks release evidence; it never serves a candidate, changes policy or reads test data.
Run with ``python -m ekyc.checks.document.type_release verify RUN_DIR --freeze-sha256 SHA``.
"""

import argparse
import hashlib
import json
import math
import stat
import sys
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from ekyc.checks.document import type_features
from ekyc.checks.document.document_type import classify_document
from ekyc.checks.document.type_features import CLASSES
from ekyc.contracts.capture import CardSide
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.io import file_sha256, write_once
from ekyc.registry import ModelEntry


@dataclass(frozen=True)
class DocumentRelease:
    run: str
    threshold: float
    temperature: float
    files: dict[str, str]


def _verify_validation_arrays(
    directory: Path, manifest: dict[str, Any], threshold: float
) -> None:
    with np.load(directory / "validation.npz", allow_pickle=False) as archive:
        p, labels = archive["probabilities"], archive["labels"]
        groups, sources = archive["groups"], archive["sources"]
    count = manifest["val"]
    if (
        p.shape != (count, len(CLASSES))
        or labels.shape != (count,)
        or groups.shape != (count,)
        or sources.shape != (count,)
        or not np.issubdtype(labels.dtype, np.integer)
        or set(labels.tolist()) != {0, 1, 2}
        or groups.dtype.kind not in {"U", "S"}
        or sources.dtype.kind not in {"U", "S"}
        or not np.isfinite(p).all()
        or np.any(p < 0)
        or np.any(p > 1)
        or not np.allclose(p.sum(1), 1, atol=1e-4)
    ):
        raise ValueError("invalid validation arrays")
    # The server promotes each float32 probability to a Python/float64 scalar.
    selected = p.astype(np.float64).max(1) >= threshold
    if int(selected.sum()) != manifest["val_confident"] or np.any(
        selected & (p.argmax(1) != labels)
    ):
        raise ValueError("validation arrays disagree with the confidence rule")
    cfg = CheckThreshold(direction="higher_is_safer", threshold=threshold)
    for probabilities, label, confident in zip(p, labels, selected, strict=True):
        side: CardSide = "back" if label == 1 else "front"
        expected = (
            ("grey", "DOCUMENT_UNCERTAIN")
            if not confident
            else ("fail", "DOCUMENT_UNSUPPORTED")
            if label == 2
            else ("pass", "DOCUMENT_SUPPORTED")
        )
        if classify_document(probabilities.tolist(), side, cfg) != expected:
            raise ValueError("server routing disagrees with validation arrays")
        if confident and label != 2:
            opposite: CardSide = "front" if side == "back" else "back"
            if classify_document(probabilities.tolist(), opposite, cfg) != (
                "fail",
                "WRONG_DOCUMENT_SIDE",
            ):
                raise ValueError("server side routing disagrees with validation arrays")


def verify_release(directory: Path, *, freeze_sha256: str) -> DocumentRelease:
    """Reject corrupt or inconsistent evidence before a candidate is registered/copied."""
    if file_sha256(directory / "freeze.json") != freeze_sha256:
        raise ValueError("freeze checksum mismatch")
    freeze: dict[str, Any] = json.loads((directory / "freeze.json").read_text())
    if freeze.get("schema_version") != 1:
        raise ValueError("unsupported release schema")
    try:
        model_id, run = freeze["run"].split("/")
        if model_id != "DOC-1":
            raise ValueError("release is not DOC-1")
        pin = ModelEntry(
            model_id=model_id, run=run, stage="candidate", files=freeze["files"]
        )
        required = {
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
        }
        if not required <= pin.files.keys():
            raise ValueError("release evidence is incomplete")
        if pin.files.keys() != required:
            raise ValueError(
                "unexpected release artifacts; keep training data separate"
            )
        for name, expected in pin.files.items():
            path = directory / name
            if path.is_symlink() or file_sha256(path) != expected:
                raise ValueError(f"artifact checksum/path mismatch: {name}")
        with zipfile.ZipFile(directory / "source.zip") as source:
            for name in (
                "type_features.py",
                "type_dataset.py",
                "card_detect.py",
                "forgery_features.py",
            ):
                path = Path(type_features.__file__).with_name(name)
                if (
                    source.read(f"source/ekyc/checks/document/{name}")
                    != path.read_bytes()
                ):
                    raise ValueError(
                        f"serving preprocessing dependency differs: {name}"
                    )
        manifest = json.loads((directory / "manifest.json").read_text())
        if manifest["feature_sha256"] != file_sha256(Path(type_features.__file__)):
            raise ValueError("serving preprocessing differs from the trained transform")
        validation = json.loads(
            (directory / "validation-verification.json").read_text()
        )
        provenance = json.loads((directory / "run.json").read_text())
        plan = json.loads((directory / "run-plan.json").read_text())
        if (
            provenance != manifest["provenance"]
            or provenance["test_read"] is not False
            or freeze["run_plan_sha256"] != pin.files["run-plan.json"]
            or any(
                provenance[key] != plan[key]
                for key in (
                    "trainer_sha256",
                    "package_sha256",
                    "development_manifest_sha256",
                )
            )
            or manifest["manifest_sha256"] != plan["development_manifest_sha256"]
            or manifest["safetensors_sha256"] != pin.files["model.safetensors"]
            or manifest["epochs"] != plan["epochs"]
            or len(manifest["history"]) != plan["epochs"]
            or manifest["optimizer_steps"] < 1
            or manifest["best_epoch"]
            != min(manifest["history"], key=lambda row: row["val_loss"])["epoch"]
        ):
            raise ValueError(
                "training recipe/provenance disagrees with frozen evidence"
            )
        if (
            freeze["independent_test_read"] is not False
            or manifest["test_read"] is not False
            or validation["test_read"] is not False
        ):
            raise ValueError("development release must not read the independent test")
        if freeze["classes"] != list(CLASSES) or manifest["classes"] != list(CLASSES):
            raise ValueError("document class order mismatch")
        if (
            freeze["model_sha256"] != pin.files["model.onnx"]
            or manifest["model_sha256"] != pin.files["model.onnx"]
        ):
            raise ValueError("model pin disagrees with release evidence")
        threshold, temperature = (
            float(freeze["threshold"]),
            float(freeze["temperature"]),
        )
        if (
            not math.isfinite(threshold)
            or not 0.8 <= threshold <= 1
            or not math.isfinite(temperature)
            or not 0.5 <= temperature <= 3
        ):
            raise ValueError("invalid calibration")
        if (
            threshold != manifest["threshold"]
            or temperature != manifest["temperature"]
            or freeze["best_epoch"] != manifest["best_epoch"]
            or any(
                validation[key] != freeze[key]
                for key in ("run", "threshold", "temperature", "best_epoch")
            )
            or validation["split"] != "val"
        ):
            raise ValueError("frozen calibration/epoch disagrees with manifest")
        if (
            freeze["confidence_rule_satisfied"] is not True
            or manifest["confidence_rule_satisfied"] is not True
            or manifest["val_confident_errors"] != 0
            or not 0 < manifest["val_confident"] <= manifest["val"]
        ):
            raise ValueError("validation confidence rule failed")
        _verify_validation_arrays(directory, manifest, threshold)
        parity = validation["parity"]
        if (
            validation["count"] != manifest["val"]
            or parity["validation_rows"] != manifest["val"]
            or parity["cpu_torch_cases"] < 6
            or parity["argmax_mismatches"] != 0
            or parity["confidence_routing_mismatches"] != 0
            or parity["best_checkpoint_state_identical"] is not True
        ):
            raise ValueError("export parity evidence failed")
        for key in ("onnx_vs_saved_validation_max_abs", "cpu_torch_vs_onnx_max_abs"):
            error = float(parity[key])
            if not math.isfinite(error) or not 0 <= error <= 1e-4:
                raise ValueError("export parity tolerance exceeded")
    except (KeyError, TypeError) as error:
        raise ValueError("malformed release evidence") from error
    return DocumentRelease(
        freeze["run"],
        threshold,
        temperature,
        {**pin.files, "freeze.json": freeze_sha256},
    )


def install_release(
    archive: Path,
    weights_root: Path,
    *,
    archive_sha256: str,
    freeze_sha256: str,
) -> DocumentRelease:
    """Verify a download in staging, then publish one immutable, non-serving run folder."""
    if file_sha256(archive) != archive_sha256:
        raise ValueError("release archive checksum mismatch")
    with zipfile.ZipFile(archive) as bundle:
        encoded = bundle.read("freeze.json")
        if hashlib.sha256(encoded).hexdigest() != freeze_sha256:
            raise ValueError("freeze checksum mismatch")
        freeze = json.loads(encoded)
        model_id, run = freeze["run"].split("/")
        if model_id != "DOC-1":
            raise ValueError("release is not DOC-1")
        pin = ModelEntry(
            model_id=model_id, run=run, stage="candidate", files=freeze["files"]
        )
        infos = bundle.infolist()
        names = [info.filename for info in infos]
        if (
            len(names) != len(set(names))
            or set(names) != {*pin.files, "freeze.json"}
            or any(
                info.is_dir() or stat.S_ISLNK(info.external_attr >> 16)
                for info in infos
            )
        ):
            raise ValueError("unexpected or unsafe release archive members")
        weights_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix=".doc1-release-", dir=weights_root
        ) as temporary:
            stage = Path(temporary)
            for info in infos:
                write_once(stage / info.filename, bundle.read(info))
            release = verify_release(stage, freeze_sha256=freeze_sha256)
            model_root = weights_root / "DOC-1"
            if model_root.is_symlink():
                raise ValueError("model directory must not be a symlink")
            model_root.mkdir(exist_ok=True)
            destination = model_root / run
            if destination.exists() or destination.is_symlink():
                try:
                    if destination.is_symlink():
                        raise ValueError("run directory is a symlink")
                    return verify_release(destination, freeze_sha256=freeze_sha256)
                except (ValueError, OSError) as error:
                    raise FileExistsError(
                        "existing run differs or is incomplete; never overwrite it"
                    ) from error
            stage.rename(destination)
            for path in destination.iterdir():
                path.chmod(0o444)
            destination.chmod(0o555)
            return release


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    verify = commands.add_parser("verify", help="verify an existing frozen run")
    verify.add_argument("directory", type=Path)
    verify.add_argument("--freeze-sha256", required=True)
    install = commands.add_parser(
        "install", help="verify and install an archive without activating it"
    )
    install.add_argument("archive", type=Path)
    install.add_argument("--weights-root", required=True, type=Path)
    install.add_argument("--archive-sha256", required=True)
    install.add_argument("--freeze-sha256", required=True)
    args = parser.parse_args()
    release = (
        verify_release(args.directory, freeze_sha256=args.freeze_sha256)
        if args.command == "verify"
        else install_release(
            args.archive,
            args.weights_root,
            archive_sha256=args.archive_sha256,
            freeze_sha256=args.freeze_sha256,
        )
    )
    sys.stdout.write(
        json.dumps(
            asdict(release),
            indent=2,
        )
        + "\n"
    )
