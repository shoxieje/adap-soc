"""Phase 3.2 gRPC parity test for `deepfake` (CommunityForensics ViT-S-384).

Usage:
  uv run --no-sync --directory backend python ../scripts/test_triton_deepfake.py
  uv run --no-sync --directory backend python ../scripts/test_triton_deepfake.py --image path/to/face.jpg
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps
import tritonclient.grpc as grpcclient

_REPO_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from ekyc.checks.person.deepfake import Deepfake, preprocess  # noqa: E402
from ekyc.timing import Timer  # noqa: E402
from ekyc.weights import weights_dir  # noqa: E402


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def _find_sample_image() -> Path | None:
    raw_root = _REPO_ROOT / "data" / "raw"
    for candidate_dir in (
        raw_root / "golden" / "sd-faces",
        raw_root / "face-celeb-vi",
        raw_root / "lfw",
    ):
        if candidate_dir.exists():
            for ext in ("*.jpg", "*.png", "*.jpeg"):
                found = next(candidate_dir.rglob(ext), None)
                if found is not None:
                    return found
    return None


def _test_raw_batched(client: grpcclient.InferenceServerClient) -> bool:
    onnx_path = weights_dir() / "communityforensics" / "vit-s-384" / "model.onnx"
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    rng = np.random.default_rng(2026)
    ok = True

    for batch in (1, 2):
        blob = rng.uniform(-1.5, 1.5, size=(batch, 3, 384, 384)).astype(np.float32)
        local_logits = np.asarray(sess.run(None, {"pixel_values": blob})[0], dtype=np.float32)

        inp = grpcclient.InferInput("pixel_values", list(blob.shape), "FP32")
        inp.set_data_from_numpy(blob)
        out_req = grpcclient.InferRequestedOutput("logits")

        t0 = time.perf_counter()
        res = client.infer(model_name="deepfake", inputs=[inp], outputs=[out_req])
        dt_ms = (time.perf_counter() - t0) * 1000.0
        triton_logits = np.asarray(res.as_numpy("logits"), dtype=np.float32)

        local_probs = _sigmoid(local_logits)
        triton_probs = _sigmoid(triton_logits)
        logit_diff = float(np.max(np.abs(local_logits - triton_logits)))
        prob_diff = float(np.max(np.abs(local_probs - triton_probs)))
        matched = (
            local_logits.shape == triton_logits.shape
            and np.allclose(local_logits, triton_logits, atol=1e-4)
            and np.allclose(local_probs, triton_probs, atol=1e-4)
        )
        tag = "PASS" if matched else "FAIL"
        print(
            f"[{tag}] deepfake raw (batch={batch}): logit_diff={logit_diff:.2e} | "
            f"prob_diff={prob_diff:.2e} | gRPC={dt_ms:.1f} ms"
        )
        if not matched:
            ok = False
    return ok


def _test_e2e_deepfake(
    client: grpcclient.InferenceServerClient, image_path: Path
) -> bool:
    img = ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")
    checker = Deepfake()
    local_p = checker.p_fake(img, Timer())

    blob = preprocess(img).astype(np.float32)
    inp = grpcclient.InferInput("pixel_values", list(blob.shape), "FP32")
    inp.set_data_from_numpy(blob)
    out_req = grpcclient.InferRequestedOutput("logits")

    t0 = time.perf_counter()
    res = client.infer(model_name="deepfake", inputs=[inp], outputs=[out_req])
    dt_ms = (time.perf_counter() - t0) * 1000.0
    logit = float(np.asarray(res.as_numpy("logits")).reshape(-1)[0])
    triton_p = float(1.0 / (1.0 + np.exp(-logit)))

    diff = abs(local_p - triton_p)
    matched = diff <= 1e-4
    tag = "PASS" if matched else "FAIL"
    print(
        f"[{tag}] e2e deepfake ({image_path.name}): local_p={local_p:.6f} "
        f"triton_p={triton_p:.6f} (diff={diff:.2e}) | gRPC={dt_ms:.1f} ms"
    )
    return matched


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Triton deepfake parity.")
    parser.add_argument("--url", default="localhost:8001", help="Triton gRPC endpoint")
    parser.add_argument("--image", type=Path, default=None, help="Optional image path")
    args = parser.parse_args()

    client = grpcclient.InferenceServerClient(url=args.url)
    if not client.is_server_ready():
        print(f"[FAIL] Triton server at {args.url} is not ready.", file=sys.stderr)
        return 1
    if not client.is_model_ready("deepfake"):
        print("[FAIL] Model 'deepfake' is not ready on Triton.", file=sys.stderr)
        return 1

    ok = _test_raw_batched(client)
    sample = args.image or _find_sample_image()
    if sample is not None:
        ok &= _test_e2e_deepfake(client, sample)
    else:
        print("[INFO] No local sample image found in data/raw; skipped e2e image check.")

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
