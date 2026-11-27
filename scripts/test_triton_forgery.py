"""Phase 3.3 gRPC parity test for `forgery` (FRG-1/r03 EfficientNet-B0).

Usage:
  uv run --no-sync --directory backend python ../scripts/test_triton_forgery.py
  uv run --no-sync --directory backend python ../scripts/test_triton_forgery.py --image path/to/card.jpg
"""

from __future__ import annotations

import argparse
import io
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps
import tritonclient.grpc as grpcclient

_REPO_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _REPO_ROOT / "backend"
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
for _p in (_BACKEND_DIR, _SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from ekyc.checks.document.card_detect import detect_card  # noqa: E402
from ekyc.checks.document.forgery import Forgery  # noqa: E402
from ekyc.checks.document.forgery_features import (  # noqa: E402
    attack_score,
    model_input,
    straighten,
)
from ekyc.timing import Timer  # noqa: E402
from ekyc.weights import weights_dir  # noqa: E402
from test_triton_quality import _make_synthetic_specimen_card  # noqa: E402


def _softmax_if_needed(raw: np.ndarray) -> np.ndarray:
    arr = np.asarray(raw, dtype=np.float32).reshape(-1)
    if not np.isclose(float(np.sum(arr)), 1.0, atol=1e-2):
        shifted = arr - float(np.max(arr))
        exp_raw = np.exp(shifted)
        return (exp_raw / float(np.sum(exp_raw))).astype(np.float32)
    return arr


def _test_raw_batched(client: grpcclient.InferenceServerClient) -> bool:
    onnx_path = weights_dir() / "FRG-1" / "r03" / "model.onnx"
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    rng = np.random.default_rng(777)
    ok = True

    for batch in (1, 2):
        blob = rng.uniform(-1.5, 1.5, size=(batch, 3, 480, 768)).astype(np.float32)
        local_probs = np.asarray(sess.run(None, {"card": blob})[0], dtype=np.float32)

        inp = grpcclient.InferInput("card", list(blob.shape), "FP32")
        inp.set_data_from_numpy(blob)
        out_req = grpcclient.InferRequestedOutput("probs")

        t0 = time.perf_counter()
        res = client.infer(model_name="forgery", inputs=[inp], outputs=[out_req])
        dt_ms = (time.perf_counter() - t0) * 1000.0
        triton_probs = np.asarray(res.as_numpy("probs"), dtype=np.float32)

        max_diff = float(np.max(np.abs(local_probs - triton_probs)))
        matched = (
            local_probs.shape == triton_probs.shape
            and np.allclose(local_probs, triton_probs, atol=1e-4)
        )
        tag = "PASS" if matched else "FAIL"
        print(
            f"[{tag}] forgery raw (batch={batch}): max_abs_diff={max_diff:.2e} | gRPC={dt_ms:.1f} ms"
        )
        if not matched:
            ok = False
    return ok


def _test_e2e_forgery(
    client: grpcclient.InferenceServerClient, image_path: Path | None
) -> bool:
    if image_path is not None:
        img = ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")
        label = image_path.name
    else:
        raw = _make_synthetic_specimen_card(blur_radius=0.0)
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
        label = "synthetic_specimen_card"

    checker = Forgery()
    t = Timer()
    local_probs = checker.predict_probs(img, t)
    local_risk = attack_score(local_probs)

    quad = detect_card(img).quad
    straight_card = straighten(img, quad)
    blob = model_input(straight_card)[np.newaxis, ...].astype(np.float32)

    inp = grpcclient.InferInput("card", list(blob.shape), "FP32")
    inp.set_data_from_numpy(blob)
    out_req = grpcclient.InferRequestedOutput("probs")

    t0 = time.perf_counter()
    res = client.infer(model_name="forgery", inputs=[inp], outputs=[out_req])
    dt_ms = (time.perf_counter() - t0) * 1000.0

    triton_probs = _softmax_if_needed(res.as_numpy("probs"))
    triton_risk = attack_score(triton_probs)

    probs_diff = float(np.max(np.abs(local_probs - triton_probs)))
    risk_diff = abs(local_risk - triton_risk)
    matched = probs_diff <= 1e-4 and risk_diff <= 1e-4
    tag = "PASS" if matched else "FAIL"
    print(
        f"[{tag}] e2e forgery ({label}): local_risk={local_risk:.6f} "
        f"triton_risk={triton_risk:.6f} (probs_diff={probs_diff:.2e}, risk_diff={risk_diff:.2e}) "
        f"| gRPC={dt_ms:.1f} ms"
    )
    return matched


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Triton forgery parity.")
    parser.add_argument("--url", default="localhost:8001", help="Triton gRPC endpoint")
    parser.add_argument("--image", type=Path, default=None, help="Optional card image path")
    args = parser.parse_args()

    client = grpcclient.InferenceServerClient(url=args.url)
    if not client.is_server_ready():
        print(f"[FAIL] Triton server at {args.url} is not ready.", file=sys.stderr)
        return 1
    if not client.is_model_ready("forgery"):
        print("[FAIL] Model 'forgery' is not ready on Triton.", file=sys.stderr)
        return 1

    ok = _test_raw_batched(client)
    ok &= _test_e2e_forgery(client, args.image)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
