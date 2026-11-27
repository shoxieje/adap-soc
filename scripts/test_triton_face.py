"""Phase 3.1 gRPC parity test for `face_det` (SCRFD) and `face_embed` (ArcFace).

Usage:
  uv run --no-sync --directory backend python ../scripts/test_triton_face.py
  uv run --no-sync --directory backend python ../scripts/test_triton_face.py --image path/to/face.jpg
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

from ekyc.checks.person.faces import InsightFace, align, cosine, decode_scrfd  # noqa: E402
from ekyc.timing import Timer  # noqa: E402
from ekyc.weights import weights_dir  # noqa: E402

SCRFD_OUT_NAMES = ("448", "471", "494", "451", "474", "497", "454", "477", "500")


def _l2_normalize(v: np.ndarray) -> np.ndarray:
    arr = np.asarray(v, dtype=np.float64)
    norms = np.maximum(np.linalg.norm(arr, axis=-1, keepdims=True), 1e-12)
    return arr / norms


def _find_sample_face() -> Path | None:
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


def _test_face_det_raw(client: grpcclient.InferenceServerClient) -> bool:
    det_path = weights_dir() / "insightface" / "buffalo_l" / "det_10g.onnx"
    sess = ort.InferenceSession(str(det_path), providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name
    rng = np.random.default_rng(123)
    ok = True

    for size in (640, 320):
        blob = rng.uniform(-1.0, 1.0, size=(1, 3, size, size)).astype(np.float32)
        local_outs = [np.asarray(o) for o in sess.run(None, {in_name: blob})]

        inp = grpcclient.InferInput("input.1", list(blob.shape), "FP32")
        inp.set_data_from_numpy(blob)
        req_outs = [grpcclient.InferRequestedOutput(name) for name in SCRFD_OUT_NAMES]

        t0 = time.perf_counter()
        res = client.infer(model_name="face_det", inputs=[inp], outputs=req_outs)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        triton_outs = [res.as_numpy(name) for name in SCRFD_OUT_NAMES]

        max_diff = max(
            float(np.max(np.abs(a - b))) for a, b in zip(local_outs, triton_outs, strict=True)
        )
        matched = all(
            a.shape == b.shape and np.allclose(a, b, atol=1e-4)
            for a, b in zip(local_outs, triton_outs, strict=True)
        )
        tag = "PASS" if matched else "FAIL"
        print(
            f"[{tag}] face_det raw ({size}x{size}): max_abs_diff={max_diff:.2e} | gRPC={dt_ms:.1f} ms"
        )
        if not matched:
            ok = False
    return ok


def _test_face_embed_raw(client: grpcclient.InferenceServerClient) -> bool:
    rec_path = weights_dir() / "insightface" / "buffalo_l" / "w600k_r50.onnx"
    sess = ort.InferenceSession(str(rec_path), providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name
    rng = np.random.default_rng(456)
    ok = True

    for batch in (1, 2):
        blob = rng.uniform(-1.0, 1.0, size=(batch, 3, 112, 112)).astype(np.float32)
        local_raw = np.asarray(sess.run(None, {in_name: blob})[0], dtype=np.float32)

        inp = grpcclient.InferInput("input.1", list(blob.shape), "FP32")
        inp.set_data_from_numpy(blob)
        req_out = grpcclient.InferRequestedOutput("683")

        t0 = time.perf_counter()
        res = client.infer(model_name="face_embed", inputs=[inp], outputs=[req_out])
        dt_ms = (time.perf_counter() - t0) * 1000.0
        triton_raw = np.asarray(res.as_numpy("683"), dtype=np.float32)

        max_diff = float(np.max(np.abs(local_raw - triton_raw)))
        local_norm = _l2_normalize(local_raw)
        triton_norm = _l2_normalize(triton_raw)
        min_cos = min(
            cosine(local_norm[i], triton_norm[i]) for i in range(batch)
        )
        matched = (
            local_raw.shape == triton_raw.shape
            and np.allclose(local_raw, triton_raw, atol=1e-4)
            and min_cos >= 0.9999
        )
        tag = "PASS" if matched else "FAIL"
        print(
            f"[{tag}] face_embed raw (batch={batch}): max_abs_diff={max_diff:.2e} | "
            f"min_cosine={min_cos:.8f} | gRPC={dt_ms:.1f} ms"
        )
        if not matched:
            ok = False
    return ok


def _test_e2e_insightface(
    client: grpcclient.InferenceServerClient, image_path: Path
) -> bool:
    img = ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")
    engine = InsightFace(input_size=640)
    t = Timer()
    local_faces = engine.detect(img, t)
    if not local_faces:
        print(f"[SKIP] e2e face image ({image_path.name}): no face detected")
        return True
    local_emb = engine.embed(img, local_faces[0], t)

    # Triton detect
    n = 640
    scale = n / max(img.size)
    w, h = max(1, round(img.width * scale)), max(1, round(img.height * scale))
    canvas = np.zeros((n, n, 3), dtype=np.float32)
    canvas[:h, :w] = np.asarray(img.resize((w, h), Image.Resampling.BILINEAR))
    det_blob = ((canvas - 127.5) / 128.0).transpose(2, 0, 1)[None].astype(np.float32)

    det_in = grpcclient.InferInput("input.1", list(det_blob.shape), "FP32")
    det_in.set_data_from_numpy(det_blob)
    det_res = client.infer(
        model_name="face_det",
        inputs=[det_in],
        outputs=[grpcclient.InferRequestedOutput(name) for name in SCRFD_OUT_NAMES],
    )
    det_outs = [det_res.as_numpy(name) for name in SCRFD_OUT_NAMES]
    boxes, scores, kps = decode_scrfd(det_outs, n, 0.5, 0.4)
    if len(scores) == 0:
        print(f"[FAIL] e2e face ({image_path.name}): Triton detected 0 faces vs local {len(local_faces)}")
        return False

    areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    top_idx = int(np.argmax(areas))
    from ekyc.checks.person.faces import Face

    t_face = Face(
        box=tuple(float(v) for v in boxes[top_idx] / scale),  # type: ignore[arg-type]
        landmarks=tuple((float(x), float(y)) for x, y in kps[top_idx] / scale),
        score=float(scores[top_idx]),
    )

    crop = np.asarray(align(img, t_face), dtype=np.float32)
    rec_blob = ((crop - 127.5) / 127.5).transpose(2, 0, 1)[None].astype(np.float32)
    rec_in = grpcclient.InferInput("input.1", list(rec_blob.shape), "FP32")
    rec_in.set_data_from_numpy(rec_blob)
    rec_res = client.infer(
        model_name="face_embed",
        inputs=[rec_in],
        outputs=[grpcclient.InferRequestedOutput("683")],
    )
    t_emb = _l2_normalize(rec_res.as_numpy("683").reshape(-1))

    cos_sim = cosine(local_emb, t_emb)
    box_diff = float(np.max(np.abs(np.array(local_faces[0].box) - np.array(t_face.box))))
    ok = len(scores) == len(local_faces) and box_diff <= 1e-3 and cos_sim >= 0.9999
    tag = "PASS" if ok else "FAIL"
    print(
        f"[{tag}] e2e face ({image_path.name}): faces={len(scores)}, "
        f"box_diff={box_diff:.2e}, cosine_sim={cos_sim:.8f}"
    )
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Triton face_det + face_embed parity.")
    parser.add_argument("--url", default="localhost:8001", help="Triton gRPC endpoint")
    parser.add_argument("--image", type=Path, default=None, help="Optional face image path")
    args = parser.parse_args()

    client = grpcclient.InferenceServerClient(url=args.url)
    if not client.is_server_ready():
        print(f"[FAIL] Triton server at {args.url} is not ready.", file=sys.stderr)
        return 1
    for m in ("face_det", "face_embed"):
        if not client.is_model_ready(m):
            print(f"[FAIL] Model {m!r} is not ready on Triton.", file=sys.stderr)
            return 1

    ok = True
    ok &= _test_face_det_raw(client)
    ok &= _test_face_embed_raw(client)

    sample = args.image or _find_sample_face()
    if sample is not None:
        ok &= _test_e2e_insightface(client, sample)
    else:
        print("[INFO] No local sample face found in data/raw; skipped e2e image check.")

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
