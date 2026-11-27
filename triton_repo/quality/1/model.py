"""Triton Python Backend for Check #1: QualityGate (CPU-only OpenCV).

Python 3.10+ compatible. Keeps identical numerical scoring and reason derivation
to `backend/ekyc/checks/document/quality.py`.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

_THIS_DIR = str(Path(__file__).resolve().parent)
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from card_detect import (  # noqa: E402
    ID1_ASPECT,
    MIN_CARD_LONG_PX,
    MIN_CARD_SHORT_PX,
    CardDetection,
    Quad,
    detect_card,
)

try:
    import triton_python_backend_utils as pb_utils
except ImportError:  # Allows importing `assess_card_bytes` locally for unit/parity tests
    pb_utils = None

CANONICAL_SIZE = (856, 540)
BLUR_SATURATION_VAR = 250.0
MAX_GLARE_RATIO = 0.05
MIN_GLARE_BLOB_SHARE = 0.004
GLARE_ABOVE_MEDIAN = 12.0
MIN_AREA_RATIO = 0.15


def _decode_image(raw: bytes) -> Image.Image:
    """Decode raw JPEG/PNG bytes upright (EXIF applied) in RGB."""
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("IMAGE_UNREADABLE") from exc
    return ImageOps.exif_transpose(img).convert("RGB")


def _straighten_canonical(img: Image.Image, quad: Quad | None) -> Image.Image:
    rgb = img.convert("RGB")
    if quad is None:
        return rgb.resize(CANONICAL_SIZE, Image.Resampling.BICUBIC)
    (tlx, tly), (trx, try_), (brx, bry), (blx, bly) = quad
    return rgb.transform(
        CANONICAL_SIZE,
        Image.Transform.QUAD,
        (tlx, tly, blx, bly, brx, bry, trx, try_),
        Image.Resampling.BICUBIC,
    )


def measure_blur(gray: np.ndarray) -> tuple[float, float]:
    """Resolution-normalized sharpness on a canonical card image."""
    var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    score = min(1.0, var / BLUR_SATURATION_VAR)
    return float(np.clip(score, 0.0, 1.0)), var


def measure_glare(rgb: np.ndarray) -> tuple[float, float]:
    """Localized specular glare on the straightened card."""
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    v = hsv[:, :, 2].astype(np.float32)
    s = hsv[:, :, 1].astype(np.float32)
    min_ch = rgb.min(axis=2).astype(np.float32)

    median_v = float(np.median(v))
    median_min = float(np.median(min_ch))
    v_cut = max(248.0, median_v + GLARE_ABOVE_MEDIAN)
    min_cut = max(240.0, median_min + GLARE_ABOVE_MEDIAN * 0.8)

    raw_mask = ((v >= v_cut) & (min_ch >= min_cut) & (s <= 25.0)).astype(np.uint8)
    total_pixels = int(v.size)
    if not np.any(raw_mask):
        return 1.0, 0.0

    num_labels, _, stats, _ = cv2.connectedComponentsWithStats(raw_mask, connectivity=8)
    min_blob_px = max(16, int(round(MIN_GLARE_BLOB_SHARE * total_pixels)))
    glare_pixels = 0
    for label_idx in range(1, num_labels):
        area = int(stats[label_idx, cv2.CC_STAT_AREA])
        if area >= min_blob_px:
            glare_pixels += area

    glare_ratio = float(glare_pixels / max(1, total_pixels))
    score = max(0.0, 1.0 - (glare_ratio / MAX_GLARE_RATIO))
    return float(np.clip(score, 0.0, 1.0)), glare_ratio


def measure_coverage(det: CardDetection) -> tuple[float, list[str]]:
    """Score card presence, pixel resolution, aspect ratio, and framing in [0, 1]."""
    if not det.is_card_like:
        return 0.0, ["CARD_NOT_FOUND"]

    reasons: list[str] = []
    sub_scores: list[float] = []

    res_ratio = min(
        det.card_width / MIN_CARD_LONG_PX,
        det.card_height / MIN_CARD_SHORT_PX,
    )
    if res_ratio < 1.0:
        res_score = float(np.clip(res_ratio * 0.45, 0.0, 0.45))
        reasons.append("CARD_CROPPED")
    else:
        res_score = 1.0
    sub_scores.append(res_score)

    if det.is_full_frame:
        aspect_dev = abs(det.aspect_ratio - ID1_ASPECT) / ID1_ASPECT
        if aspect_dev > 0.22:
            sub_scores.append(float(np.clip(1.0 - aspect_dev, 0.0, 0.45)))
            reasons.append("CARD_CROPPED")
    else:
        if det.clipped:
            sub_scores.append(0.35)
            reasons.append("CARD_CROPPED")
        if det.area_ratio < MIN_AREA_RATIO:
            sub_scores.append(
                float(np.clip(det.area_ratio / MIN_AREA_RATIO * 0.45, 0.0, 0.45))
            )
            reasons.append("CARD_CROPPED")

    return float(min(sub_scores)), sorted(set(reasons))


def _assess_single_image(
    img: Image.Image,
) -> tuple[float, dict[str, float], dict[str, Any], Quad | None]:
    """Evaluate one card side on canonical resolution."""
    det = detect_card(img)
    canonical = _straighten_canonical(img, det.quad)
    rgb = np.asarray(canonical, dtype=np.uint8)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

    coverage_score, cov_reasons = measure_coverage(det)
    blur_score, lap_var = measure_blur(gray)
    glare_score, glare_ratio = measure_glare(rgb)

    overall_score = float(min(coverage_score, blur_score, glare_score))
    components = {
        "coverage_score": coverage_score,
        "blur_score": blur_score,
        "glare_score": glare_score,
        "card_not_found": 0.0 if "CARD_NOT_FOUND" in cov_reasons else 1.0,
        "card_cropped": 0.0 if "CARD_CROPPED" in cov_reasons else 1.0,
    }
    evidence: dict[str, Any] = {
        "card_found": det.is_card_like,
        "quad_detected": det.quad is not None,
        "card_width_px": round(det.card_width, 1),
        "card_height_px": round(det.card_height, 1),
        "area_ratio": round(det.area_ratio, 4),
        "coverage_score": round(coverage_score, 4),
        "blur_score": round(blur_score, 4),
        "laplacian_var": round(lap_var, 2),
        "glare_ratio": round(glare_ratio, 4),
        "glare_score": round(glare_score, 4),
    }
    return overall_score, components, evidence, det.quad


def _quad_to_array(quad: Quad | None) -> np.ndarray:
    if quad is None:
        return np.full((4, 2), np.nan, dtype=np.float64)
    return np.asarray(quad, dtype=np.float64).reshape(4, 2)


def assess_card_bytes(
    front_bytes: bytes | None,
    back_bytes: bytes | None = None,
    threshold: float = 0.5,
) -> tuple[float, bool, np.ndarray, np.ndarray, list[str], dict[str, Any]]:
    """Run QualityGate assessment on raw image bytes."""
    nan_quad = np.full((4, 2), np.nan, dtype=np.float64)
    sides = [
        ("front", front_bytes),
        ("back", back_bytes),
    ]
    provided = [(name, raw) for name, raw in sides if raw]
    if not provided:
        return -1.0, False, nan_quad.copy(), nan_quad.copy(), ["MISSING_INPUT"], {}

    scores: list[float] = []
    evidence: dict[str, Any] = {}
    quads: dict[str, np.ndarray] = {"front": nan_quad.copy(), "back": nan_quad.copy()}
    min_components = {
        "coverage_score": 1.0,
        "blur_score": 1.0,
        "glare_score": 1.0,
        "card_not_found": 1.0,
        "card_cropped": 1.0,
    }

    for side_name, raw in provided:
        try:
            img = _decode_image(raw)
        except ValueError:
            return -1.0, False, nan_quad.copy(), nan_quad.copy(), ["IMAGE_UNREADABLE"], {}

        s, comp, ev, quad = _assess_single_image(img)
        scores.append(s)
        quads[side_name] = _quad_to_array(quad)
        for k, v in comp.items():
            min_components[k] = min(min_components[k], v)
        evidence[f"{side_name}_metrics"] = ev

    final_score = float(min(scores)) if scores else 0.0
    passed = bool(final_score >= threshold)
    reasons: list[str] = []
    if not passed:
        if min_components.get("card_not_found", 1.0) < 0.5:
            reasons.append("CARD_NOT_FOUND")
        else:
            if (
                min_components.get("card_cropped", 1.0) < 0.5
                or min_components.get("coverage_score", 1.0) < threshold
            ):
                reasons.append("CARD_CROPPED")
            if min_components.get("blur_score", 1.0) < threshold:
                reasons.append("CARD_BLURRED")
            if min_components.get("glare_score", 1.0) < threshold:
                reasons.append("GLARE_DETECTED")

    return (
        final_score,
        passed,
        quads["front"],
        quads["back"],
        sorted(set(reasons)),
        evidence,
    )


def _extract_bytes(tensor: Any) -> bytes | None:
    if tensor is None:
        return None
    arr = tensor.as_numpy().reshape(-1)
    if arr.size == 0:
        return None
    val = arr[0]
    if isinstance(val, (bytes, bytearray)):
        raw = bytes(val)
    elif isinstance(val, np.bytes_):
        raw = bytes(val)
    elif isinstance(val, str):
        raw = val.encode("utf-8")
    else:
        raw = bytes(val)
    return raw if len(raw) > 0 else None


class TritonPythonModel:
    """Triton Inference Server Python backend entrypoint for `quality`."""

    def initialize(self, args: dict[str, Any]) -> None:  # noqa: ARG002
        return None

    def execute(self, requests: list[Any]) -> list[Any]:
        if pb_utils is None:
            raise RuntimeError("triton_python_backend_utils is not available")

        responses = []
        for request in requests:
            front_bytes = _extract_bytes(
                pb_utils.get_input_tensor_by_name(request, "image_front")
            )
            back_bytes = _extract_bytes(
                pb_utils.get_input_tensor_by_name(request, "image_back")
            )
            thr_tensor = pb_utils.get_input_tensor_by_name(request, "threshold")
            threshold = (
                float(thr_tensor.as_numpy().reshape(-1)[0])
                if thr_tensor is not None and thr_tensor.as_numpy().size > 0
                else 0.5
            )

            score, passed, q_front, q_back, reasons, evidence = assess_card_bytes(
                front_bytes, back_bytes, threshold
            )

            out_tensors = [
                pb_utils.Tensor("score", np.array([score], dtype=np.float32)),
                pb_utils.Tensor("passed", np.array([passed], dtype=np.bool_)),
                pb_utils.Tensor("quad_front", q_front.astype(np.float64)),
                pb_utils.Tensor("quad_back", q_back.astype(np.float64)),
                pb_utils.Tensor(
                    "reasons_json",
                    np.array([json.dumps(reasons).encode("utf-8")], dtype=np.object_),
                ),
                pb_utils.Tensor(
                    "evidence_json",
                    np.array([json.dumps(evidence).encode("utf-8")], dtype=np.object_),
                ),
            ]
            responses.append(pb_utils.InferenceResponse(output_tensors=out_tensors))
        return responses

    def finalize(self) -> None:
        return None
