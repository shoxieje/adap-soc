"""Phase 5 comprehensive parity & edge-case verification for Triton eKYC pipeline.

Runs identical synthetic + sample inputs through BOTH:
1. Legacy in-process Python checks (`backend/ekyc/checks/`)
2. NVIDIA Triton Inference Server via gRPC (`TritonEkycClient` -> `ekyc_pipeline`)

Mandatory verification criteria:
- Scores (`quality_gate`, `forgery`, `deepfake`, `liveness`, `face_match`): `np.allclose(..., atol=1e-4)`
- Face embedding (`still_embedding` 512-d): Cosine Similarity `>= 0.9999`
- OCR characters & structured fields: 100% exact match, zero raw PII in `evidence`
- Edge cases (`CARD_BLURRED`, `GLARE_DETECTED`): `early_exit=True` and ONLY `quality` invoked
- Expired CCCD (`EXPIRED_DOCUMENT`): exact `cccd_rules` parity

Usage:
  uv run --no-sync --directory backend python ../scripts/verify_triton_parity.py
  uv run --no-sync --directory backend python ../scripts/verify_triton_parity.py --benchmark
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timezone
import io
import json
from pathlib import Path
import sys
import time
from typing import Any, Mapping

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

_REPO_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from ekyc.checks.document.forgery import Forgery  # noqa: E402
from ekyc.checks.document.ocr import OCRCheck, card_field_sink_scope  # noqa: E402
from ekyc.checks.document.quality import QualityGate  # noqa: E402
from ekyc.checks.document.rules import CCCDRules  # noqa: E402
from ekyc.checks.person.deepfake import Deepfake  # noqa: E402
from ekyc.checks.person.face_match import FaceMatch  # noqa: E402
from ekyc.checks.person.faces import InsightFace, cosine  # noqa: E402
from ekyc.checks.person.liveness import Liveness  # noqa: E402
from ekyc.checks.triton_client import TritonEkycClient, TritonPipelineResult  # noqa: E402
from ekyc.contracts.capture import CardCapture  # noqa: E402
from ekyc.contracts.check import CheckInput, CheckResult  # noqa: E402
from ekyc.contracts.liveness import LivenessCapture, LivenessFrame  # noqa: E402
from ekyc.contracts.thresholds import Thresholds  # noqa: E402
from ekyc.policy.thresholds import load_thresholds  # noqa: E402
from ekyc.storage.captures import new_capture_id, save_capture  # noqa: E402
from ekyc.timing import Timer  # noqa: E402


class _MemoryImageStore:
    def __init__(self) -> None:
        self._blobs: dict[str, bytes] = {}

    def put(self, ref: str, data: bytes) -> None:
        self._blobs[ref] = data

    def get(self, ref: str) -> bytes:
        return self._blobs[ref]


class _MemoryCardFieldSink:
    def __init__(self) -> None:
        self.fields: dict[str, str] = {}
        self.confidences: dict[str, float] = {}

    def save(
        self,
        *,
        case_id: str,
        capture_id: str,
        fields: Mapping[str, str],
        confidences: Mapping[str, float],
    ) -> None:
        _ = (case_id, capture_id)
        self.fields = dict(fields)
        self.confidences = dict(confidences)


@dataclass
class LocalPipelineResult:
    checks: dict[str, CheckResult]
    ocr_fields: dict[str, str]
    ocr_confidences: dict[str, float]
    still_embedding: np.ndarray | None
    latency_ms: int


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


def _pil_to_jpeg(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=95)
    return buf.getvalue()


def _make_synthetic_card_bytes(
    *,
    portrait: Image.Image | None,
    expiry_date: str = "01/01/2039",
    blur_radius: float = 0.0,
    add_glare: bool = False,
) -> bytes:
    """Create a synthetic CCCD specimen card with mandatory watermark (no real citizen data)."""
    frame = Image.new("RGB", (1280, 860), (24, 30, 42))
    draw = ImageDraw.Draw(frame)

    x0, y0, x1, y1 = 140, 115, 1140, 745
    # Neutral gray-green background (~208) so specular glare (255) clearly exceeds median + 12
    draw.rectangle([x0, y0, x1, y1], fill=(205, 212, 210), outline=(25, 70, 110), width=4)
    draw.rectangle([x0 + 25, y0 + 20, x1 - 25, y0 + 85], fill=(18, 86, 136))

    portrait_box = (x0 + 35, y0 + 125, x0 + 255, y0 + 415)
    if portrait is not None:
        pw = portrait_box[2] - portrait_box[0]
        ph = portrait_box[3] - portrait_box[1]
        resized_p = ImageOps.fit(portrait.convert("RGB"), (pw, ph), Image.Resampling.BICUBIC)
        frame.paste(resized_p, (portrait_box[0], portrait_box[1]))
        draw = ImageDraw.Draw(frame)
        draw.rectangle(portrait_box, outline=(25, 35, 50), width=3)
    else:
        draw.rectangle(portrait_box, fill=(70, 95, 125), outline=(25, 35, 50), width=3)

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
        ("Có giá trị đến / Date of expiry:", expiry_date),
    ]
    for idx, (lbl, val) in enumerate(rows):
        ry = y0 + 130 + idx * 88
        draw.text((x0 + 295, ry), lbl, fill=(30, 45, 70), font=font_lbl)
        draw.text((x0 + 295, ry + 32), val, fill=(10, 15, 25), font=font_val)

    draw.text(
        (x0 + 295, y1 - 55),
        "MẪU / SPECIMEN – SYNTHETIC (TEST ONLY)",
        fill=(180, 30, 30),
        font=font_wm,
    )

    if add_glare:
        # Bright desaturated specular hotspot covering ~7% of card area (triggers GLARE_DETECTED)
        draw.ellipse([x0 + 480, y0 + 200, x0 + 760, y0 + 450], fill=(255, 255, 255))

    if blur_radius > 0.0:
        frame = frame.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    return _pil_to_jpeg(frame)


def _run_local_pipeline(
    card_front: bytes,
    *,
    still_image: bytes | None,
    liveness_frames: list[bytes] | None,
    liveness_t_ms: list[int] | None,
    challenge: list[str],
    as_of: date,
    thresholds: Thresholds,
    run_downstream_on_fail: bool = False,
) -> LocalPipelineResult:
    t0 = time.perf_counter()
    store = _MemoryImageStore()

    front_img = ImageOps.exif_transpose(Image.open(io.BytesIO(card_front))).convert("RGB")
    store.put("img_front", card_front)
    front_cap_id = new_capture_id()
    save_capture(
        store,  # type: ignore[arg-type]
        CardCapture(
            capture_id=front_cap_id,
            side="front",
            image="img_front",
            mime="image/jpeg",
            width=front_img.width,
            height=front_img.height,
            captured_at=datetime(2026, 11, 26, tzinfo=timezone.utc),
        ),
    )
    refs: dict[str, str] = {"card_front": front_cap_id}

    still_img: Image.Image | None = None
    if still_image is not None:
        still_img = ImageOps.exif_transpose(Image.open(io.BytesIO(still_image))).convert("RGB")
        store.put("img_still", still_image)
        live_frames: list[LivenessFrame] = []
        frame_list = liveness_frames or [still_image]
        t_list = liveness_t_ms or [i * 100 for i in range(len(frame_list))]
        for idx, (fb, t_ms) in enumerate(zip(frame_list, t_list, strict=True)):
            ref = f"img_fr_{idx}"
            store.put(ref, fb)
            live_frames.append(LivenessFrame(t_ms=t_ms, image=ref))
        live_cap_id = new_capture_id()
        save_capture(
            store,  # type: ignore[arg-type]
            LivenessCapture(
                capture_id=live_cap_id,
                session_nonce="parity-nonce",
                challenge=challenge,
                still="img_still",
                frames=live_frames,
                decode_fps=10,
                duration_ms=max(100, (t_list[-1] - t_list[0]) + 100),
                width=still_img.width,
                height=still_img.height,
            ),
        )
        refs["liveness_capture"] = live_cap_id

    inp = CheckInput(subject_id="parity-case", as_of=as_of, refs=refs)
    checks: dict[str, CheckResult] = {}

    q_res = QualityGate(store=lambda: store).run(inp, thresholds.checks["quality_gate"])  # type: ignore[arg-type]
    checks["quality_gate"] = q_res
    if q_res.status != "pass" and not run_downstream_on_fail:
        return LocalPipelineResult(
            checks=checks,
            ocr_fields={},
            ocr_confidences={},
            still_embedding=None,
            latency_ms=round((time.perf_counter() - t0) * 1000),
        )

    sink = _MemoryCardFieldSink()
    with card_field_sink_scope(sink):
        checks["ocr"] = OCRCheck(store=lambda: store).run(inp, thresholds.checks["ocr"])  # type: ignore[arg-type]

    checks["cccd_rules"] = CCCDRules().run(
        CheckInput(subject_id="parity-case", as_of=as_of, fields=sink.fields),
        thresholds.checks["cccd_rules"],
    )
    checks["forgery"] = Forgery(store=lambda: store).run(inp, thresholds.checks["forgery"])  # type: ignore[arg-type]

    still_embedding: np.ndarray | None = None
    if still_img is not None:
        checks["deepfake"] = Deepfake(store=lambda: store).run(inp, thresholds.checks["deepfake"])  # type: ignore[arg-type]
        checks["face_match"] = FaceMatch(store=lambda: store).run(inp, thresholds.checks["face_match"])  # type: ignore[arg-type]
        if liveness_frames:
            checks["liveness"] = Liveness(store=lambda: store).run(inp, thresholds.checks["liveness"])  # type: ignore[arg-type]
        engine320 = InsightFace(input_size=320)
        timer = Timer()
        faces = engine320.detect(still_img, timer)
        if faces:
            still_embedding = engine320.embed(still_img, faces[0], timer).astype(np.float32)

    return LocalPipelineResult(
        checks=checks,
        ocr_fields=sink.fields,
        ocr_confidences=sink.confidences,
        still_embedding=still_embedding,
        latency_ms=round((time.perf_counter() - t0) * 1000),
    )


def _assert_score_parity(name: str, local: CheckResult, triton: CheckResult) -> tuple[bool, str]:
    assert local.status == triton.status, f"{name} status: {local.status} != {triton.status}"
    assert local.reasons == triton.reasons, f"{name} reasons: {local.reasons} != {triton.reasons}"
    if local.score is None or triton.score is None:
        assert local.score is None and triton.score is None, (
            f"{name} score None mismatch: {local.score} vs {triton.score}"
        )
        return True, f"status={triton.status}, score=None"
    diff = abs(float(local.score) - float(triton.score))
    ok = bool(np.allclose([local.score], [triton.score], atol=1e-4))
    return ok, f"local={local.score:.6f} triton={triton.score:.6f} diff={diff:.2e} status={triton.status}"


def verify_all_cases(client: TritonEkycClient, face_path: Path | None) -> bool:
    thresholds = load_thresholds()
    as_of = date(2026, 11, 26)

    portrait_img = (
        ImageOps.exif_transpose(Image.open(face_path)).convert("RGB")
        if face_path is not None
        else None
    )
    still_bytes = _pil_to_jpeg(portrait_img) if portrait_img is not None else None
    frames = [still_bytes] * 4 if still_bytes is not None else None
    t_ms = [0, 100, 200, 300] if frames is not None else None

    all_ok = True

    # ---- Case 1: Full pipeline parity ----
    crisp_card = _make_synthetic_card_bytes(portrait=portrait_img, expiry_date="01/01/2039")
    local_full = _run_local_pipeline(
        crisp_card,
        still_image=still_bytes,
        liveness_frames=frames,
        liveness_t_ms=t_ms,
        challenge=["straight"],
        as_of=as_of,
        thresholds=thresholds,
    )
    triton_full: TritonPipelineResult = client.verify(
        crisp_card,
        still_image=still_bytes,
        liveness_frames=frames,
        liveness_t_ms=t_ms,
        challenge=["straight"],
        as_of=as_of,
        thresholds=thresholds,
    )
    assert triton_full.early_exit is False, "Expected full pipeline (early_exit=False)"
    print(f"\n=== Case 1: full_valid_pipeline (local={local_full.latency_ms} ms, triton_gRPC={triton_full.latency_ms} ms) ===")
    for chk_name in sorted(local_full.checks.keys()):
        ok, detail = _assert_score_parity(chk_name, local_full.checks[chk_name], triton_full.checks[chk_name])
        print(f"  [{'PASS' if ok else 'FAIL'}] {chk_name:12s}: {detail}")
        all_ok &= ok

    ocr_exact = local_full.ocr_fields == triton_full.ocr_fields and len(triton_full.ocr_fields) >= 5
    ocr_ev_json = json.dumps(triton_full.checks["ocr"].evidence, ensure_ascii=False)
    no_pii_leak = all(v not in ocr_ev_json for v in triton_full.ocr_fields.values() if len(v) >= 4)
    print(
        f"  [{'PASS' if (ocr_exact and no_pii_leak) else 'FAIL'}] ocr_fields  : "
        f"exact_match={ocr_exact}, keys={sorted(triton_full.ocr_fields.keys())}, no_pii_leak={no_pii_leak}"
    )
    all_ok &= ocr_exact and no_pii_leak

    if local_full.still_embedding is not None and triton_full.still_embedding is not None:
        cos_sim = cosine(
            local_full.still_embedding.astype(np.float64),
            triton_full.still_embedding.astype(np.float64),
        )
        cos_ok = cos_sim >= 0.9999
        print(f"  [{'PASS' if cos_ok else 'FAIL'}] face_vec_512: cosine_sim={cos_sim:.8f} (target >= 0.9999)")
        all_ok &= cos_ok

    # ---- Case 2: Blurry card edge case -> Early exit ----
    blur_card = _make_synthetic_card_bytes(portrait=portrait_img, blur_radius=10.0)
    local_blur = _run_local_pipeline(
        blur_card, still_image=still_bytes, liveness_frames=frames, liveness_t_ms=t_ms,
        challenge=["straight"], as_of=as_of, thresholds=thresholds,
    )
    triton_blur = client.verify(
        blur_card, still_image=still_bytes, liveness_frames=frames, liveness_t_ms=t_ms,
        challenge=["straight"], as_of=as_of, thresholds=thresholds,
    )
    ok_b, detail_b = _assert_score_parity(
        "quality_gate", local_blur.checks["quality_gate"], triton_blur.checks["quality_gate"]
    )
    early_b = (
        triton_blur.early_exit is True
        and triton_blur.models_invoked == ["quality"]
        and "CARD_BLURRED" in triton_blur.checks["quality_gate"].reasons
    )
    print(f"\n=== Case 2: edge_blurred_card (gRPC={triton_blur.latency_ms} ms) ===")
    print(
        f"  [{'PASS' if (ok_b and early_b) else 'FAIL'}] early_exit={triton_blur.early_exit}, "
        f"models_invoked={triton_blur.models_invoked}, reasons={triton_blur.checks['quality_gate'].reasons}, {detail_b}"
    )
    all_ok &= ok_b and early_b

    # ---- Case 3: Glare card edge case -> Early exit ----
    glare_card = _make_synthetic_card_bytes(portrait=portrait_img, add_glare=True)
    local_glare = _run_local_pipeline(
        glare_card, still_image=still_bytes, liveness_frames=frames, liveness_t_ms=t_ms,
        challenge=["straight"], as_of=as_of, thresholds=thresholds,
    )
    triton_glare = client.verify(
        glare_card, still_image=still_bytes, liveness_frames=frames, liveness_t_ms=t_ms,
        challenge=["straight"], as_of=as_of, thresholds=thresholds,
    )
    ok_g, detail_g = _assert_score_parity(
        "quality_gate", local_glare.checks["quality_gate"], triton_glare.checks["quality_gate"]
    )
    early_g = (
        triton_glare.early_exit is True
        and triton_glare.models_invoked == ["quality"]
        and "GLARE_DETECTED" in triton_glare.checks["quality_gate"].reasons
    )
    print(f"\n=== Case 3: edge_glare_card (gRPC={triton_glare.latency_ms} ms) ===")
    print(
        f"  [{'PASS' if (ok_g and early_g) else 'FAIL'}] early_exit={triton_glare.early_exit}, "
        f"models_invoked={triton_glare.models_invoked}, reasons={triton_glare.checks['quality_gate'].reasons}, {detail_g}"
    )
    all_ok &= ok_g and early_g

    # ---- Case 4: Expired CCCD (document-only) ----
    exp_card = _make_synthetic_card_bytes(portrait=portrait_img, expiry_date="01/01/2020")
    local_exp = _run_local_pipeline(
        exp_card, still_image=None, liveness_frames=None, liveness_t_ms=None,
        challenge=["straight"], as_of=as_of, thresholds=thresholds,
    )
    triton_exp = client.verify(exp_card, as_of=as_of, thresholds=thresholds)
    print(f"\n=== Case 4: edge_expired_card (gRPC={triton_exp.latency_ms} ms) ===")
    for chk_name in ("quality_gate", "ocr", "cccd_rules", "forgery"):
        ok_e, detail_e = _assert_score_parity(
            chk_name, local_exp.checks[chk_name], triton_exp.checks[chk_name]
        )
        print(f"  [{'PASS' if ok_e else 'FAIL'}] {chk_name:12s}: {detail_e}")
        all_ok &= ok_e
    exp_rules_ok = triton_exp.checks["cccd_rules"].reasons == ["EXPIRED_DOCUMENT"]
    print(f"  [{'PASS' if exp_rules_ok else 'FAIL'}] rules_reasons={triton_exp.checks['cccd_rules'].reasons}")
    all_ok &= exp_rules_ok

    return all_ok


def run_benchmark(url: str, total_requests: int, concurrency: int) -> None:
    """Measure gRPC throughput and latency on `quality` and `liveness_spoof` without extra downloads."""
    import tritonclient.grpc as grpcclient

    card_bytes = _make_synthetic_card_bytes(portrait=None)

    def _call_quality(_: int) -> float:
        cli = grpcclient.InferenceServerClient(url=url)
        inp = grpcclient.InferInput("image_front", [1], "BYTES")
        inp.set_data_from_numpy(np.array([card_bytes], dtype=np.object_))
        thr = grpcclient.InferInput("threshold", [1], "FP32")
        thr.set_data_from_numpy(np.array([0.5], dtype=np.float32))
        t0 = time.perf_counter()
        cli.infer("quality", inputs=[inp, thr], outputs=[grpcclient.InferRequestedOutput("score")])
        return (time.perf_counter() - t0) * 1000.0

    # Warm-up 1 request
    _call_quality(0)

    t_wall0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        latencies = list(pool.map(_call_quality, range(total_requests)))
    wall_s = time.perf_counter() - t_wall0
    arr = np.array(latencies, dtype=np.float64)
    print(
        f"\n=== gRPC Benchmark (`quality`, n={total_requests}, concurrency={concurrency}) ===\n"
        f"  throughput={total_requests / wall_s:.2f} req/s | "
        f"mean={arr.mean():.1f} ms | p50={np.percentile(arr, 50):.1f} ms | "
        f"p95={np.percentile(arr, 95):.1f} ms | max={arr.max():.1f} ms"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify full eKYC Triton parity and edge cases.")
    parser.add_argument("--url", default="localhost:8001", help="Triton gRPC endpoint")
    parser.add_argument("--face", type=Path, default=None, help="Optional face image path")
    parser.add_argument("--benchmark", action="store_true", help="Also run gRPC throughput benchmark")
    parser.add_argument("--bench-requests", type=int, default=8, help="Benchmark request count")
    parser.add_argument("--bench-concurrency", type=int, default=2, help="Benchmark concurrency")
    args = parser.parse_args()

    client = TritonEkycClient(url=args.url)
    if not client.is_ready():
        print(f"[FAIL] Triton 'ekyc_pipeline' at {args.url} is not ready.", file=sys.stderr)
        return 1

    face_path = args.face or _find_sample_face()
    if face_path is None:
        print("[WARN] No face image found in data/raw; person checks will be skipped.", file=sys.stderr)

    ok = verify_all_cases(client, face_path)
    if args.benchmark:
        run_benchmark(args.url, args.bench_requests, args.bench_concurrency)

    print("\nFINAL VERDICT:", "ALL PARITY CHECKS PASSED" if ok else "PARITY CHECK FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
