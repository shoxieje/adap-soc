"""Phase 4 smoke test for Triton BLS orchestrator (`ekyc_pipeline`) via `TritonEkycClient`.

Tests:
1. Early-exit branch on a blurry synthetic specimen card (only `quality` is invoked).
2. Full parallel branch on a crisp synthetic OCR card + face still + liveness frames.

Usage:
  uv run --no-sync --directory backend python ../scripts/test_triton_pipeline.py
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from datetime import date
from pathlib import Path

from PIL import Image, ImageOps

_REPO_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _REPO_ROOT / "backend"
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
for _p in (_BACKEND_DIR, _SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from ekyc.checks.triton_client import TritonEkycClient  # noqa: E402
from ekyc.policy.thresholds import load_thresholds  # noqa: E402
from test_triton_ocr import _make_synthetic_ocr_card  # noqa: E402
from test_triton_quality import _make_synthetic_specimen_card  # noqa: E402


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


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke-test Triton BLS ekyc_pipeline.")
    parser.add_argument("--url", default="localhost:8001", help="Triton gRPC endpoint")
    parser.add_argument("--face", type=Path, default=None, help="Optional face image path")
    args = parser.parse_args()

    client = TritonEkycClient(url=args.url)
    if not client.is_ready():
        print(f"[FAIL] Model 'ekyc_pipeline' at {args.url} is not ready.", file=sys.stderr)
        return 1

    thresholds = load_thresholds()
    as_of = date(2026, 11, 26)

    # Case 1: Blurry card MUST trigger early exit and invoke ONLY `quality`.
    blurry_bytes = _make_synthetic_specimen_card(blur_radius=10.0)
    r_blur = client.verify(blurry_bytes, as_of=as_of, thresholds=thresholds)
    assert r_blur.early_exit is True, f"Expected early_exit=True, got {r_blur}"
    assert r_blur.models_invoked == ["quality"], (
        f"Expected only ['quality'] invoked, got {r_blur.models_invoked}"
    )
    assert list(r_blur.checks.keys()) == ["quality_gate"], r_blur.checks.keys()
    assert r_blur.checks["quality_gate"].status == "fail", r_blur.checks["quality_gate"]
    print(
        f"[PASS] early_exit (blurred card): models_invoked={r_blur.models_invoked}, "
        f"status={r_blur.checks['quality_gate'].status}, reasons={r_blur.checks['quality_gate'].reasons}, "
        f"gRPC={r_blur.latency_ms} ms"
    )

    # Case 2: Crisp synthetic CCCD + still + liveness frames -> parallel execution
    crisp_card_bytes = _pil_to_jpeg(_make_synthetic_ocr_card())
    face_path = args.face or _find_sample_face()
    if face_path is not None:
        still_bytes = _pil_to_jpeg(ImageOps.exif_transpose(Image.open(face_path)).convert("RGB"))
        frames = [still_bytes] * 4
        t_ms = [0, 100, 200, 300]
    else:
        still_bytes = None
        frames = None
        t_ms = None

    r_full = client.verify(
        crisp_card_bytes,
        still_image=still_bytes,
        liveness_frames=frames,
        liveness_t_ms=t_ms,
        challenge=["straight"],
        as_of=as_of,
        thresholds=thresholds,
    )
    assert r_full.early_exit is False, f"Expected early_exit=False, got {r_full}"
    for expected_check in ("quality_gate", "ocr", "cccd_rules", "forgery"):
        assert expected_check in r_full.checks, f"Missing {expected_check}"
    if still_bytes is not None:
        for expected_check in ("deepfake", "face_match", "liveness"):
            assert expected_check in r_full.checks, f"Missing {expected_check}"
        assert r_full.still_embedding is not None and r_full.still_embedding.shape == (512,)

    # Verify zero raw OCR PII appears in OCR CheckResult.evidence
    ocr_ev_str = json.dumps(r_full.checks["ocr"].evidence, ensure_ascii=False)
    for secret_val in r_full.ocr_fields.values():
        if len(secret_val) >= 4:
            assert secret_val not in ocr_ev_str, f"PII leak detected in OCR evidence: {secret_val}"

    print(
        f"[PASS] full_pipeline: checks={sorted(r_full.checks.keys())}, "
        f"models_invoked={r_full.models_invoked}, "
        f"ocr_fields_keys={sorted(r_full.ocr_fields.keys())}, "
        f"rules_status={r_full.checks['cccd_rules'].status}, "
        f"has_emb={r_full.still_embedding is not None}, "
        f"gRPC={r_full.latency_ms} ms"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
