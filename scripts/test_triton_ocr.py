"""Phase 3.4 gRPC parity test for `ocr_det` (PP-OCRv3 DBNet) and `ocr_rec` (VieSVTR v7).

Usage:
  uv run --no-sync --directory backend python ../scripts/test_triton_ocr.py
  uv run --no-sync --directory backend python ../scripts/test_triton_ocr.py --image path/to/card.jpg
"""

from __future__ import annotations

import argparse
import io
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw, ImageFont, ImageOps
import tritonclient.grpc as grpcclient

_REPO_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from ekyc.checks.document.card_detect import detect_card  # noqa: E402
from ekyc.checks.document.ocr import (  # noqa: E402
    OnnxOCREngine,
    RuleBasedRegexExtractor,
    TextLine,
    _postprocess_det,
    _preprocess_det,
    _preprocess_rec,
    _straighten_card,
    _suppress_red_overlay,
    decode_ctc_greedy,
)
from ekyc.timing import Timer  # noqa: E402
from ekyc.weights import weights_dir  # noqa: E402


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _make_synthetic_ocr_card() -> Image.Image:
    """Create a synthetic CCCD card image with watermark and crisp synthetic Vietnamese text."""
    frame = Image.new("RGB", (1280, 860), (26, 32, 44))
    draw = ImageDraw.Draw(frame)

    x0, y0, x1, y1 = 140, 115, 1140, 745
    draw.rectangle([x0, y0, x1, y1], fill=(242, 245, 243), outline=(25, 70, 110), width=4)
    draw.rectangle([x0 + 25, y0 + 20, x1 - 25, y0 + 85], fill=(18, 86, 136))
    draw.rectangle([x0 + 35, y0 + 130, x0 + 265, y0 + 430], fill=(70, 95, 125), outline=(25, 35, 50), width=3)

    font_hdr = _load_font(26)
    font_lbl = _load_font(22)
    font_val = _load_font(26)
    font_wm = _load_font(22)

    draw.text((x0 + 50, y0 + 38), "MẪU / SPECIMEN - SYNTHETIC", fill=(255, 230, 120), font=font_hdr)

    rows = [
        ("Số định danh / ID No.:", "001099012345"),
        ("Họ và tên / Full name:", "NGUYEN VAN MAU"),
        ("Ngày sinh / Date of birth:", "01/01/1999"),
        ("Giới tính / Sex:", "Nam"),
        ("Có giá trị đến / Date of expiry:", "01/01/2039"),
    ]
    for idx, (lbl, val) in enumerate(rows):
        ry = y0 + 130 + idx * 88
        draw.text((x0 + 300, ry), lbl, fill=(35, 55, 80), font=font_lbl)
        draw.text((x0 + 300, ry + 32), val, fill=(10, 15, 25), font=font_val)

    draw.text((x0 + 300, y1 - 55), "MẪU / SPECIMEN – SYNTHETIC (TEST ONLY)", fill=(190, 35, 35), font=font_wm)

    buf = io.BytesIO()
    frame.save(buf, format="JPEG", quality=95)
    buf.seek(0)
    return ImageOps.exif_transpose(Image.open(buf)).convert("RGB")


def _test_ocr_det_raw(client: grpcclient.InferenceServerClient) -> bool:
    det_path = weights_dir() / "ocr-1" / "ppocrv3-viesvtr-v7" / "det.onnx"
    sess = ort.InferenceSession(str(det_path), providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name
    rng = np.random.default_rng(301)
    ok = True

    for shape in ((1, 3, 544, 864), (1, 3, 608, 960)):
        blob = rng.uniform(-1.5, 1.5, size=shape).astype(np.float32)
        local_out = np.asarray(sess.run(None, {in_name: blob})[0], dtype=np.float32)

        inp = grpcclient.InferInput("x", list(blob.shape), "FP32")
        inp.set_data_from_numpy(blob)
        out_req = grpcclient.InferRequestedOutput("fetch_name_0")

        t0 = time.perf_counter()
        res = client.infer(model_name="ocr_det", inputs=[inp], outputs=[out_req])
        dt_ms = (time.perf_counter() - t0) * 1000.0
        triton_out = np.asarray(res.as_numpy("fetch_name_0"), dtype=np.float32)

        max_diff = float(np.max(np.abs(local_out - triton_out)))
        matched = local_out.shape == triton_out.shape and np.allclose(local_out, triton_out, atol=1e-4)
        tag = "PASS" if matched else "FAIL"
        print(f"[{tag}] ocr_det raw {shape}: max_abs_diff={max_diff:.2e} | gRPC={dt_ms:.1f} ms")
        if not matched:
            ok = False
    return ok


def _test_ocr_rec_raw(client: grpcclient.InferenceServerClient) -> bool:
    rec_path = weights_dir() / "ocr-1" / "ppocrv3-viesvtr-v7" / "viesvtr_v7.onnx"
    sess = ort.InferenceSession(str(rec_path), providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name
    rng = np.random.default_rng(302)
    ok = True

    for shape in ((1, 3, 64, 128), (1, 3, 64, 320)):
        blob = rng.uniform(-1.0, 1.0, size=shape).astype(np.float32)
        local_out = np.asarray(sess.run(None, {in_name: blob})[0], dtype=np.float32)

        inp = grpcclient.InferInput("image", list(blob.shape), "FP32")
        inp.set_data_from_numpy(blob)
        out_req = grpcclient.InferRequestedOutput("logits")

        t0 = time.perf_counter()
        res = client.infer(model_name="ocr_rec", inputs=[inp], outputs=[out_req])
        dt_ms = (time.perf_counter() - t0) * 1000.0
        triton_out = np.asarray(res.as_numpy("logits"), dtype=np.float32)

        max_diff = float(np.max(np.abs(local_out - triton_out)))
        matched = local_out.shape == triton_out.shape and np.allclose(local_out, triton_out, atol=1e-4)
        tag = "PASS" if matched else "FAIL"
        print(f"[{tag}] ocr_rec raw {shape}: max_abs_diff={max_diff:.2e} | gRPC={dt_ms:.1f} ms")
        if not matched:
            ok = False
    return ok


def _test_e2e_ocr(
    client: grpcclient.InferenceServerClient, image_path: Path | None
) -> bool:
    if image_path is not None:
        img = ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")
        label = image_path.name
    else:
        img = _make_synthetic_ocr_card()
        label = "synthetic_ocr_specimen"

    engine = OnnxOCREngine()
    local_lines = engine.extract_lines(img, Timer())
    local_fields, _ = RuleBasedRegexExtractor.parse_lines(local_lines)

    t0 = time.perf_counter()
    det = detect_card(img)
    card_img = _straighten_card(img, det.quad)
    rgb = _suppress_red_overlay(np.asarray(card_img, dtype=np.uint8))
    orig_h, orig_w = rgb.shape[:2]

    det_blob, sx, sy = _preprocess_det(rgb)
    det_in = grpcclient.InferInput("x", list(det_blob.shape), "FP32")
    det_in.set_data_from_numpy(det_blob.astype(np.float32))
    det_res = client.infer(
        model_name="ocr_det",
        inputs=[det_in],
        outputs=[grpcclient.InferRequestedOutput("fetch_name_0")],
    )
    prob_map = np.asarray(det_res.as_numpy("fetch_name_0"), dtype=np.float32)
    boxes = _postprocess_det(prob_map, sx, sy, orig_w, orig_h)

    triton_lines: list[TextLine] = []
    for x1, y1, x2, y2 in boxes:
        crop = rgb[y1:y2, x1:x2]
        if crop.size == 0:
            continue
        rec_blob = _preprocess_rec(crop).astype(np.float32)
        rec_in = grpcclient.InferInput("image", list(rec_blob.shape), "FP32")
        rec_in.set_data_from_numpy(rec_blob)
        rec_res = client.infer(
            model_name="ocr_rec",
            inputs=[rec_in],
            outputs=[grpcclient.InferRequestedOutput("logits")],
        )
        logits = np.asarray(rec_res.as_numpy("logits"), dtype=np.float32)
        text, conf = decode_ctc_greedy(logits)
        if text:
            triton_lines.append(
                TextLine(text=text, confidence=conf, box=(float(x1), float(y1), float(x2), float(y2)))
            )
    dt_ms = (time.perf_counter() - t0) * 1000.0
    triton_fields, _ = RuleBasedRegexExtractor.parse_lines(triton_lines)

    local_texts = [line.text for line in local_lines]
    triton_texts = [line.text for line in triton_lines]
    conf_diff = (
        max(abs(a.confidence - b.confidence) for a, b in zip(local_lines, triton_lines, strict=True))
        if len(local_lines) == len(triton_lines) and local_lines
        else (0.0 if len(local_lines) == len(triton_lines) else 1.0)
    )
    matched = (
        len(triton_lines) > 0
        and local_texts == triton_texts
        and conf_diff <= 1e-4
        and local_fields == triton_fields
    )
    tag = "PASS" if matched else "FAIL"
    print(
        f"[{tag}] e2e ocr ({label}): lines={len(triton_lines)}, "
        f"exact_text_match={local_texts == triton_texts}, conf_diff={conf_diff:.2e}, "
        f"fields={sorted(triton_fields.keys())} | gRPC_total={dt_ms:.1f} ms"
    )
    if not matched:
        print("  Local lines :", local_texts, file=sys.stderr)
        print("  Triton lines:", triton_texts, file=sys.stderr)
    return matched


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Triton ocr_det + ocr_rec parity.")
    parser.add_argument("--url", default="localhost:8001", help="Triton gRPC endpoint")
    parser.add_argument("--image", type=Path, default=None, help="Optional card image path")
    args = parser.parse_args()

    client = grpcclient.InferenceServerClient(url=args.url)
    if not client.is_server_ready():
        print(f"[FAIL] Triton server at {args.url} is not ready.", file=sys.stderr)
        return 1
    for m in ("ocr_det", "ocr_rec"):
        if not client.is_model_ready(m):
            print(f"[FAIL] Model {m!r} is not ready on Triton.", file=sys.stderr)
            return 1

    ok = True
    ok &= _test_ocr_det_raw(client)
    ok &= _test_ocr_rec_raw(client)
    ok &= _test_e2e_ocr(client, args.image)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
