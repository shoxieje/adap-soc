"""Prepare Triton ONNX model artifacts from pinned weights in `data/weights/`.

Verifies SHA-256 against `backend/ekyc/models.yaml` (D-038) and applies minimal
metadata patches where upstream ONNX files hardcode static dim_value on dynamic axes.
Source weights in `data/weights/` are never modified.

Usage:
  uv run --no-sync --directory backend python ../scripts/prepare_triton_models.py --models face
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

import onnx

_REPO_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from ekyc.io import file_sha256  # noqa: E402
from ekyc.registry import active_model  # noqa: E402
from ekyc.weights import weights_dir  # noqa: E402


def _verify_pinned_source(model_id: str, filename: str) -> Path:
    entry = active_model(model_id)
    if filename not in entry.files:
        raise KeyError(f"{filename!r} is not pinned under active model {model_id!r}")
    src = weights_dir() / entry.model_id / entry.run / filename
    if not src.exists():
        raise FileNotFoundError(f"Missing pinned weight file: {src}")
    actual_sha = file_sha256(src)
    expected_sha = entry.files[filename]
    if actual_sha != expected_sha:
        raise ValueError(
            f"SHA-256 mismatch for {src}: expected {expected_sha}, got {actual_sha}"
        )
    return src


def patch_scrfd_dynamic_outputs(model: onnx.ModelProto) -> onnx.ModelProto:
    """Allow dynamic anchor counts on SCRFD outputs (supports 640x640 and 320x320)."""
    for out in model.graph.output:
        dims = out.type.tensor_type.shape.dim
        if dims:
            dims[0].ClearField("dim_value")
            dims[0].dim_param = f"anchors_{out.name}"
    onnx.checker.check_model(model)
    return model


def patch_arcface_dynamic_batch(model: onnx.ModelProto) -> onnx.ModelProto:
    """Allow dynamic batch size on ArcFace input and output `683`."""
    for tensor in (*model.graph.input, *model.graph.output):
        dims = tensor.type.tensor_type.shape.dim
        if dims:
            dims[0].ClearField("dim_value")
            dims[0].dim_param = "batch"
    onnx.checker.check_model(model)
    return model


def _prepare_single_onnx(
    *,
    model_id: str,
    filename: str,
    triton_name: str,
    patcher: Callable[[onnx.ModelProto], onnx.ModelProto] | None = None,
) -> None:
    src = _verify_pinned_source(model_id, filename)
    dst = _REPO_ROOT / "triton_repo" / triton_name / "1" / "model.onnx"
    dst.parent.mkdir(parents=True, exist_ok=True)

    if patcher is None:
        dst.write_bytes(src.read_bytes())
    else:
        model = onnx.load(str(src))
        model = patcher(model)
        onnx.save(model, str(dst))

    size_mb = dst.stat().st_size / 1e6
    print(f"[OK] {triton_name}: {src.name} (SHA-256 verified) -> {dst} ({size_mb:.2f} MB)")


def prepare_face() -> None:
    _prepare_single_onnx(
        model_id="insightface",
        filename="det_10g.onnx",
        triton_name="face_det",
        patcher=patch_scrfd_dynamic_outputs,
    )
    _prepare_single_onnx(
        model_id="insightface",
        filename="w600k_r50.onnx",
        triton_name="face_embed",
        patcher=patch_arcface_dynamic_batch,
    )


def prepare_deepfake() -> None:
    _prepare_single_onnx(
        model_id="communityforensics",
        filename="model.onnx",
        triton_name="deepfake",
        patcher=None,
    )


def prepare_forgery() -> None:
    _prepare_single_onnx(
        model_id="FRG-1",
        filename="model.onnx",
        triton_name="forgery",
        patcher=None,
    )


def prepare_ocr() -> None:
    _prepare_single_onnx(
        model_id="ocr-1",
        filename="det.onnx",
        triton_name="ocr_det",
        patcher=None,
    )
    _prepare_single_onnx(
        model_id="ocr-1",
        filename="viesvtr_v7.onnx",
        triton_name="ocr_rec",
        patcher=None,
    )


def prepare_liveness() -> None:
    _prepare_single_onnx(
        model_id="LIVE-1",
        filename="model.onnx",
        triton_name="liveness_spoof",
        patcher=None,
    )


MODEL_PREPARERS: dict[str, Callable[[], None]] = {
    "face": prepare_face,
    "deepfake": prepare_deepfake,
    "forgery": prepare_forgery,
    "ocr": prepare_ocr,
    "liveness": prepare_liveness,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare Triton ONNX models from pinned weights.")
    parser.add_argument(
        "--models",
        nargs="+",
        choices=[*MODEL_PREPARERS.keys(), "all"],
        default=["face"],
        help="Model groups to prepare",
    )
    args = parser.parse_args()

    targets = list(MODEL_PREPARERS.keys()) if "all" in args.models else args.models
    for name in targets:
        MODEL_PREPARERS[name]()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
