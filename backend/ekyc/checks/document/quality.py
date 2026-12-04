"""Check #1: Quality gate for card captures (blur, glare, crop, card presence).

Pure computer-vision heuristics via OpenCV (architecture §4, Check #1):
- Card presence & coverage: locates an ID-1 card quad, rejects random noise / blank
  frames (`CARD_NOT_FOUND`), and penalizes cropped or undersized cards (`CARD_CROPPED`).
- Blur: Laplacian variance measured on the straightened card at canonical 856 x 540
  resolution (10 px/mm), so sharpness is comparable across synthetic and high-res cameras.
- Glare: localized desaturated specular hotspots brighter than the card's own luminance
  level (avoids false positives on clean white-background cards). Emits `GLARE_DETECTED`
  so policy R1b maps glare failures to `retake_hint="lighting"`.

Scores are combined into [0, 1] where higher is safer; thresholds come from `cfg`.
"""

from collections.abc import Callable
from typing import Any

import cv2
import numpy as np
from PIL import Image

from ekyc.checks.base import (
    CheckFailure,
    Score,
    ScoredCheck,
    check_result,
    status_from_score,
)
from ekyc.checks.document.card_detect import (
    ID1_ASPECT,
    MIN_CARD_LONG_PX,
    MIN_CARD_SHORT_PX,
    CardDetection,
    detect_card,
)
from ekyc.checks.document.forgery_features import Quad
from ekyc.checks.images import load_image
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.storage.captures import load_card
from ekyc.storage.store import ImageStore, StoreError, open_store
from ekyc.timing import Timer

CANONICAL_SIZE = (856, 540)  # 10 px/mm for ID-1 card (85.6 x 54 mm)
BLUR_SATURATION_VAR = 250.0  # Laplacian variance at canonical 856x540 -> score 1.0
MAX_GLARE_RATIO = 0.05  # >= 5% localized specular glare area -> score 0.0
MIN_GLARE_BLOB_SHARE = (
    0.004  # ignore isolated single-pixel highlights (< 0.4% card area)
)
MIN_AREA_RATIO = 0.15  # card must cover >= 15% of an uncropped camera frame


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
    """Resolution-normalized sharpness on a canonical card image.

    Returns (blur_score in [0, 1], laplacian_var).
    """
    var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    score = min(1.0, var / BLUR_SATURATION_VAR)
    return float(np.clip(score, 0.0, 1.0)), var


def measure_glare(rgb: np.ndarray) -> tuple[float, float]:
    """Localized clipping that interrupts detail, rather than bright paper area.

    Diffuse lighting commonly clips an edge-connected substrate region. A white patch
    in an unused region is also harmless. Count an interior clipped component only when
    its surrounding ring contains dark neutral detail that the patch can obscure.
    """
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    v = hsv[:, :, 2].astype(np.float32)
    s = hsv[:, :, 1].astype(np.float32)
    min_ch = rgb.min(axis=2).astype(np.float32)

    raw_mask = ((v >= 248) & (min_ch >= 240) & (s <= 25)).astype(np.uint8)
    total_pixels = int(v.size)
    if not np.any(raw_mask):
        return 1.0, 0.0

    # Filter isolated pixels/text edges: keep contiguous specular glare blobs only
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
        raw_mask, connectivity=8
    )
    min_blob_px = max(16, int(round(MIN_GLARE_BLOB_SHARE * total_pixels)))
    neutral_detail = (rgb.max(2) < 170) & (
        rgb.max(2).astype(np.int16) - rgb.min(2) < 65
    )
    glare_pixels = 0
    for label_idx in range(1, num_labels):
        x, y, width, height, area = (int(n) for n in stats[label_idx])
        if (
            area < min_blob_px
            or x <= 1
            or y <= 1
            or x + width >= rgb.shape[1] - 1
            or y + height >= rgb.shape[0] - 1
        ):
            continue
        component = (labels == label_idx).astype(np.uint8)
        ring = (cv2.dilate(component, np.ones((21, 21), np.uint8)) != 0) & (
            component == 0
        )
        if int((ring & neutral_detail).sum()) >= max(12, int(ring.sum() * 0.008)):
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

    # Minimum resolution on the card itself (catches 25% area crops and distant shots)
    res_ratio = min(
        det.card_width / MIN_CARD_LONG_PX,
        det.card_height / MIN_CARD_SHORT_PX,
    )
    if res_ratio < 1.0:
        # Steep penalty below minimum readable resolution so 25% crops clearly fail
        res_score = float(np.clip(res_ratio * 0.45, 0.0, 0.45))
        reasons.append("CARD_CROPPED")
    else:
        res_score = 1.0
    sub_scores.append(res_score)

    # Full-frame aspect ratio check when no inner quad was detected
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


class QualityGate(ScoredCheck):
    name = "quality_gate"
    number = 1
    model_version = "opencv-v3"

    def __init__(self, store: Callable[[], ImageStore] = open_store) -> None:
        self._store = store

    def _assess_single_image(
        self, img: Image.Image, t: Timer
    ) -> tuple[float, dict[str, float], dict[str, Any]]:
        """Evaluate one card side on canonical resolution."""
        with t.stage("card_detect"):
            det = detect_card(img)

        with t.stage("cv_preprocess"):
            canonical = _straighten_canonical(img, det.quad)
            rgb = np.asarray(canonical, dtype=np.uint8)
            gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

        with t.stage("metrics"):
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
        return overall_score, components, evidence

    def _score(self, inp: CheckInput, t: Timer) -> Score:
        front_id = inp.refs.get("card_front")
        back_id = inp.refs.get("card_back")
        if front_id is None and back_id is None:
            raise CheckFailure("MISSING_INPUT")

        store = self._store()
        scores: list[float] = []
        evidence: dict[str, Any] = {}
        min_components = {
            "coverage_score": 1.0,
            "blur_score": 1.0,
            "glare_score": 1.0,
            "card_not_found": 1.0,
            "card_cropped": 1.0,
        }

        for side_name, cap_id in (("front", front_id), ("back", back_id)):
            if cap_id is None:
                continue
            with t.stage(f"load_{side_name}"):
                try:
                    card = load_card(store, cap_id)
                    img = load_image(store, card.image)
                except StoreError, ValueError:
                    raise CheckFailure("IMAGE_UNREADABLE")

            s, comp, ev = self._assess_single_image(img, t)
            scores.append(s)
            for k, v in comp.items():
                min_components[k] = min(min_components[k], v)
            evidence[f"{side_name}_metrics"] = ev

        final_score = float(min(scores)) if scores else 0.0
        evidence["_components"] = min_components
        return Score(value=final_score, reasons=[], evidence=evidence)

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        """Score card quality and derive diagnostic reasons strictly from `cfg`."""
        t = Timer()
        try:
            s = self._score(inp, t)
        except CheckFailure as e:
            return check_result(
                self.name,
                cfg,
                t,
                status="error",
                score=None,
                reasons=[e.code],
                evidence={},
                model_version=self.model_version,
            )

        evidence = dict(s.evidence)
        components: dict[str, float] = evidence.pop("_components", {})
        if cfg.threshold is None:
            return check_result(
                self.name,
                cfg,
                t,
                status="error",
                score=s.value,
                reasons=["THRESHOLD_NOT_SET"],
                evidence=evidence,
                model_version=self.model_version,
            )

        status = status_from_score(s.value, cfg)
        reasons: list[str] = []
        if status != "pass":
            cut = cfg.threshold
            if components.get("card_not_found", 1.0) < 0.5:
                reasons.append("CARD_NOT_FOUND")
            else:
                if (
                    components.get("card_cropped", 1.0) < 0.5
                    or components.get("coverage_score", 1.0) < cut
                ):
                    reasons.append("CARD_CROPPED")
                if components.get("blur_score", 1.0) < cut:
                    reasons.append("CARD_BLURRED")
                if components.get("glare_score", 1.0) < cut:
                    reasons.append("GLARE_DETECTED")
        return check_result(
            self.name,
            cfg,
            t,
            status=status,
            score=s.value,
            reasons=sorted(set(reasons)),
            evidence=evidence,
            model_version=self.model_version,
        )
