"""Phase 2 MVP gRPC smoke test & parity check for Triton `quality` model.

Usage:
  uv run --directory backend python ../scripts/test_triton_quality.py
  uv run --directory backend python ../scripts/test_triton_quality.py --image path/to/card.jpg
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps
import tritonclient.grpc as grpcclient

_REPO_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from ekyc.checks.document.quality import QualityGate  # noqa: E402
from ekyc.contracts.check import CheckInput  # noqa: E402
from ekyc.contracts.thresholds import CheckThreshold  # noqa: E402
from ekyc.storage.captures import new_capture_id, save_capture  # noqa: E402
from ekyc.contracts.capture import CardCapture  # noqa: E402
from ekyc.storage.store import ImageStore  # noqa: E402


class _MemoryImageStore:
    """Minimal in-memory ImageStore for running `QualityGate` in-process without disk."""

    def __init__(self) -> None:
        self._blobs: dict[str, bytes] = {}

    def put(self, ref: str, data: bytes) -> None:
        self._blobs[ref] = data

    def get(self, ref: str) -> bytes:
        return self._blobs[ref]


def _make_synthetic_specimen_card(*, blur_radius: float = 0.0) -> bytes:
    """Generate a synthetic ID-1 card frame with mandatory MẪU / SPECIMEN watermark."""
    frame = Image.new("RGB", (1280, 860), (24, 30, 42))
    draw = ImageDraw.Draw(frame)

    # Dark textured backdrop outside the card
    rng = np.random.default_rng(42)
    noise = rng.integers(-8, 9, size=(860, 1280, 3), dtype=np.int16)
    arr = np.clip(np.asarray(frame, dtype=np.int16) + noise, 0, 255).astype(np.uint8)
    frame = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(frame)

    # Card region (1000 x 630 -> ID-1 ~1.587)
    x0, y0, x1, y1 = 140, 115, 1140, 745
    draw.rectangle([x0, y0, x1, y1], fill=(235, 240, 238), outline=(30, 80, 120), width=4)
    draw.rectangle([x0 + 25, y0 + 25, x1 - 25, y0 + 95], fill=(18, 86, 136))
    draw.rectangle([x0 + 35, y0 + 140, x0 + 275, y0 + 460], fill=(70, 95, 125), outline=(25, 35, 50), width=3)

    # Synthetic text-like high-contrast bars (no real citizen data)
    for row_idx in range(6):
        ry = y0 + 150 + row_idx * 55
        draw.rectangle([x0 + 320, ry, x0 + 520, ry + 18], fill=(35, 45, 60))
        draw.rectangle([x0 + 545, ry, x1 - 60, ry + 22], fill=(20, 25, 35))

    # Visible mandatory synthetic specimen watermark
    draw.text((x0 + 310, y0 + 45), "MAU / SPECIMEN - SYNTHETIC", fill=(255, 230, 120))
    draw.text((x0 + 320, y1 - 75), "MAU / SPECIMEN - SYNTHETIC (TEST ONLY)", fill=(180, 30, 30))

    if blur_radius > 0.0:
        frame = frame.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    buf = io.BytesIO()
    frame.save(buf, format="JPEG", quality=95)
    return buf.getvalue()


def _run_local_quality(
    front_bytes: bytes,
    back_bytes: bytes | None,
    threshold: float,
) -> dict[str, Any]:
    """Run original `QualityGate` directly on the exact same byte inputs."""
    store = _MemoryImageStore()
    refs: dict[str, str] = {}

    front_opened = Image.open(io.BytesIO(front_bytes))
    front_mime = "image/png" if front_opened.format == "PNG" else "image/jpeg"
    front_img = ImageOps.exif_transpose(front_opened).convert("RGB")
    front_ref = "img_front"
    store.put(front_ref, front_bytes)
    front_cap_id = new_capture_id()
    save_capture(
        store,  # type: ignore[arg-type]
        CardCapture(
            capture_id=front_cap_id,
            side="front",
            image=front_ref,
            mime=front_mime,
            width=front_img.width,
            height=front_img.height,
            captured_at=datetime(2026, 11, 26, tzinfo=timezone.utc),
        ),
    )
    refs["card_front"] = front_cap_id

    if back_bytes:
        back_opened = Image.open(io.BytesIO(back_bytes))
        back_mime = "image/png" if back_opened.format == "PNG" else "image/jpeg"
        back_img = ImageOps.exif_transpose(back_opened).convert("RGB")
        back_ref = "img_back"
        store.put(back_ref, back_bytes)
        back_cap_id = new_capture_id()
        save_capture(
            store,  # type: ignore[arg-type]
            CardCapture(
                capture_id=back_cap_id,
                side="back",
                image=back_ref,
                mime=back_mime,
                width=back_img.width,
                height=back_img.height,
                captured_at=datetime(2026, 11, 26, tzinfo=timezone.utc),
            ),
        )
        refs["card_back"] = back_cap_id

    gate = QualityGate(store=lambda: store)  # type: ignore[arg-type]
    cfg = CheckThreshold(direction="higher_is_safer", threshold=threshold)
    res = gate.run(CheckInput(subject_id="triton-smoke", as_of=date(2026, 11, 26), refs=refs), cfg)
    return {
        "score": float(res.score) if res.score is not None else -1.0,
        "passed": res.status == "pass",
        "reasons": sorted(res.reasons),
        "evidence": res.evidence,
        "latency_ms": res.latency_ms,
    }


def _decode_bytes_scalar(arr: np.ndarray) -> str:
    val = arr.reshape(-1)[0]
    if isinstance(val, (bytes, bytearray, np.bytes_)):
        return bytes(val).decode("utf-8")
    return str(val)


def _run_triton_quality(
    client: grpcclient.InferenceServerClient,
    front_bytes: bytes,
    back_bytes: bytes | None,
    threshold: float,
) -> dict[str, Any]:
    inputs: list[grpcclient.InferInput] = []

    inp_front = grpcclient.InferInput("image_front", [1], "BYTES")
    inp_front.set_data_from_numpy(np.array([front_bytes], dtype=np.object_))
    inputs.append(inp_front)

    if back_bytes:
        inp_back = grpcclient.InferInput("image_back", [1], "BYTES")
        inp_back.set_data_from_numpy(np.array([back_bytes], dtype=np.object_))
        inputs.append(inp_back)

    inp_thr = grpcclient.InferInput("threshold", [1], "FP32")
    inp_thr.set_data_from_numpy(np.array([threshold], dtype=np.float32))
    inputs.append(inp_thr)

    outputs = [
        grpcclient.InferRequestedOutput("score"),
        grpcclient.InferRequestedOutput("passed"),
        grpcclient.InferRequestedOutput("quad_front"),
        grpcclient.InferRequestedOutput("quad_back"),
        grpcclient.InferRequestedOutput("reasons_json"),
        grpcclient.InferRequestedOutput("evidence_json"),
    ]

    t0 = time.perf_counter()
    res = client.infer(model_name="quality", inputs=inputs, outputs=outputs)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    return {
        "score": float(res.as_numpy("score").reshape(-1)[0]),
        "passed": bool(res.as_numpy("passed").reshape(-1)[0]),
        "quad_front": res.as_numpy("quad_front"),
        "quad_back": res.as_numpy("quad_back"),
        "reasons": sorted(json.loads(_decode_bytes_scalar(res.as_numpy("reasons_json")))),
        "evidence": json.loads(_decode_bytes_scalar(res.as_numpy("evidence_json"))),
        "latency_ms": elapsed_ms,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Test Triton gRPC quality model + parity.")
    parser.add_argument("--url", default="localhost:8001", help="Triton gRPC endpoint")
    parser.add_argument("--image", type=Path, default=None, help="Optional front card image path")
    parser.add_argument("--back", type=Path, default=None, help="Optional back card image path")
    parser.add_argument("--threshold", type=float, default=0.5, help="Quality pass threshold")
    args = parser.parse_args()

    client = grpcclient.InferenceServerClient(url=args.url)
    if not client.is_server_ready():
        print(f"[FAIL] Triton server at {args.url} is not ready.", file=sys.stderr)
        return 1
    if not client.is_model_ready("quality"):
        print("[FAIL] Model 'quality' is not ready on Triton.", file=sys.stderr)
        return 1

    back_bytes = args.back.read_bytes() if args.back else None
    if args.image is not None:
        cases = [(args.image.name, args.image.read_bytes(), back_bytes)]
    else:
        cases = [
            ("synthetic_crisp_card", _make_synthetic_specimen_card(blur_radius=0.0), back_bytes),
            ("synthetic_blurred_card", _make_synthetic_specimen_card(blur_radius=10.0), back_bytes),
        ]

    all_ok = True
    for label, front_raw, back_raw in cases:
        local = _run_local_quality(front_raw, back_raw, args.threshold)
        triton = _run_triton_quality(client, front_raw, back_raw, args.threshold)

        score_diff = abs(local["score"] - triton["score"])
        parity_ok = (
            score_diff <= 1e-4
            and local["passed"] == triton["passed"]
            and local["reasons"] == triton["reasons"]
            and local["evidence"] == triton["evidence"]
        )
        status_tag = "PASS" if parity_ok else "FAIL"
        print(
            f"[{status_tag}] {label}: "
            f"local_score={local['score']:.4f} triton_score={triton['score']:.4f} "
            f"(diff={score_diff:.2e}) | passed={triton['passed']} | "
            f"reasons={triton['reasons']} | gRPC={triton['latency_ms']:.1f} ms"
        )
        if not parity_ok:
            all_ok = False
            print("  Local evidence :", local["evidence"], file=sys.stderr)
            print("  Triton evidence:", triton["evidence"], file=sys.stderr)

    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
