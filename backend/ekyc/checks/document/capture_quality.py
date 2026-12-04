"""Generic capture validity before family recognition; no ID-card shape assumption."""

from collections.abc import Callable
from typing import Any

import cv2
import numpy as np
from PIL import Image

from ekyc.checks.base import CheckFailure, check_result, status_from_score
from ekyc.checks.document.card_detect import detect_card
from ekyc.checks.document.forgery_features import straighten
from ekyc.checks.document.quality import measure_glare
from ekyc.checks.images import load_image
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.storage.captures import load_card
from ekyc.storage.store import ImageStore, StoreError, open_store
from ekyc.timing import Timer


def capture_metrics(rgb: np.ndarray) -> dict[str, float]:
    height, width = rgb.shape[:2]
    small = cv2.resize(
        rgb, (640, max(1, round(height * 640 / width))), interpolation=cv2.INTER_AREA
    )
    image = Image.fromarray(rgb)
    candidate = detect_card(image)
    focus_rgb = (
        np.asarray(straighten(image, candidate.quad))
        if candidate.quad is not None
        else rgb
    )
    fh, fw = focus_rgb.shape[:2]
    focus_gray = cv2.cvtColor(
        cv2.resize(
            focus_rgb, (640, max(1, round(fh * 640 / fw))), interpolation=cv2.INTER_AREA
        ),
        cv2.COLOR_RGB2GRAY,
    )
    # Peripheral captions/borders cannot make an empty or defocused capture usable.
    core = focus_gray[
        int(focus_gray.shape[0] * 0.05) : max(
            int(focus_gray.shape[0] * 0.9), int(focus_gray.shape[0] * 0.05) + 1
        ),
        20:-20,
    ]
    contrast = float(core.std())
    focus = float(cv2.Laplacian(core, cv2.CV_64F).var())
    edges = float((cv2.Canny(core, 80, 160) > 0).mean())
    glare_score, glare_ratio = measure_glare(
        cv2.resize(focus_rgb, (856, 540), interpolation=cv2.INTER_AREA)
    )
    neutral = (small.max(2) < 100) & (small.max(2).astype(np.int16) - small.min(2) < 35)
    _, _, stats, _ = cv2.connectedComponentsWithStats(
        neutral.astype(np.uint8), connectivity=8
    )
    clipped = 0
    for x, y, w, h, area in stats[1:]:
        if (
            3 <= h <= 55
            and 1 <= w <= 60
            and 6 <= area <= 900
            and (x == 0 or y == 0 or x + w == small.shape[1] or y + h == small.shape[0])
        ):
            clipped += 1
    return {
        "contrast": contrast,
        "focus_variance": focus,
        "edge_fraction": edges,
        "clipped_glyphs": float(clipped),
        "contrast_score": min(1.0, contrast / 20),
        "focus_score": min(1.0, focus / 20),
        "noise_score": float(np.clip((0.42 - edges) / 0.14, 0, 1)),
        "framing_score": 0.0
        if clipped >= 2
        and not (
            candidate.quad is not None
            and not candidate.clipped
            and 0.15 <= candidate.area_ratio < 0.95
        )
        else 1.0,
        "glare_score": glare_score,
        "glare_ratio": glare_ratio,
    }


class CaptureQuality:
    name = "capture_quality"
    number = 14
    model_version = "capture-v1"

    def __init__(self, store: Callable[[], ImageStore] = open_store) -> None:
        self._store = store

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        timer = Timer()
        evidence: dict[str, Any] = {}
        scores = []
        reasons = []
        try:
            store = self._store()
            for side in ("front", "back"):
                ref = inp.refs.get(f"card_{side}")
                if ref is None:
                    continue
                with timer.stage("load"):
                    card = load_card(store, ref)
                    if card.side != side:
                        raise CheckFailure("CAPTURE_SIDE_MISMATCH")
                    image = load_image(store, card.image)
                with timer.stage("metrics"):
                    metrics = capture_metrics(np.asarray(image.convert("RGB")))
                evidence[side] = metrics
                scores.append(
                    min(
                        metrics[key]
                        for key in (
                            "contrast_score",
                            "focus_score",
                            "noise_score",
                            "framing_score",
                            "glare_score",
                        )
                    )
                )
                if cfg.threshold is not None:
                    if metrics["contrast_score"] < cfg.threshold:
                        reasons.append(
                            "CARD_NOT_FOUND"
                            if metrics["contrast"] < 1
                            else "CAPTURE_LOW_CONTRAST"
                        )
                    else:
                        for key, code in [
                            ("focus_score", "CARD_BLURRED"),
                            ("noise_score", "CAPTURE_NOISY"),
                            ("framing_score", "CARD_CROPPED"),
                            ("glare_score", "GLARE_DETECTED"),
                        ]:
                            if metrics[key] < cfg.threshold:
                                reasons.append(code)
            if not scores:
                raise CheckFailure("MISSING_INPUT")
        except (CheckFailure, StoreError, ValueError) as error:
            return check_result(
                self.name,
                cfg,
                timer,
                status="error",
                score=None,
                reasons=[
                    error.code
                    if isinstance(error, CheckFailure)
                    else "IMAGE_UNREADABLE"
                ],
                evidence=evidence,
                model_version=self.model_version,
            )
        score = float(min(scores))
        return check_result(
            self.name,
            cfg,
            timer,
            status="error" if cfg.threshold is None else status_from_score(score, cfg),
            score=score,
            reasons=["THRESHOLD_NOT_SET"]
            if cfg.threshold is None
            else sorted(set(reasons)),
            evidence=evidence,
            model_version=self.model_version,
        )
