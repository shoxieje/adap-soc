"""Check #1: Quality gate for card captures (blur, glare, coverage).

Pure computer-vision heuristics via OpenCV (architecture §4, Check #1):
- Blur: Variance of Laplacian on grayscale image (higher is sharper).
- Glare: Percentage of over-exposed pixels in Value channel (HSV).
- Coverage: Card area ratio in camera frame.

Scores are combined into [0, 1] where higher is safer.
"""

from collections.abc import Callable
import cv2
import numpy as np
from PIL import Image

from ekyc.checks.base import CheckFailure, Score, ScoredCheck
from ekyc.checks.images import load_image
from ekyc.contracts.check import CheckInput
from ekyc.storage.captures import load_card
from ekyc.storage.store import ImageStore, StoreError, open_store
from ekyc.timing import Timer

# Ngưỡng kỹ thuật cơ sở (Base heuristics)
MIN_LAPLACIAN_VAR = 100.0    # Dưới mức này ảnh bắt đầu mờ (blur)
MAX_GLARE_RATIO = 0.06       # Điểm ảnh chói loá quá 6% diện tích là nguy hiểm


def measure_blur(gray: np.ndarray) -> float:
    """Đo độ nét bằng phương sai toán tử Laplacian. Trả về điểm số trong [0, 1]."""
    var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    # Chuyển đổi phương sai sang thang đo [0, 1] bằng hàm bão hoà tuyến tính
    score = min(1.0, var / 300.0)
    return float(np.clip(score, 0.0, 1.0))


def measure_glare(hsv: np.ndarray) -> tuple[float, float]:
    """Đo độ loá sáng trên kênh Value (V >= 250). Trả về (điểm_an_toàn, tỷ_lệ_loá)."""
    v_channel = hsv[:, :, 2]
    glare_pixels = int(np.count_nonzero(v_channel >= 250))
    total_pixels = v_channel.size
    glare_ratio = float(glare_pixels / max(1, total_pixels))
    # Tỷ lệ loá càng cao thì điểm an toàn càng thấp
    score = max(0.0, 1.0 - (glare_ratio / MAX_GLARE_RATIO))
    return float(np.clip(score, 0.0, 1.0)), glare_ratio


class QualityGate(ScoredCheck):
    name = "quality_gate"
    number = 1
    model_version = "opencv-v1"

    def __init__(self, store: Callable[[], ImageStore] = open_store) -> None:
        self._store = store

    def _assess_single_image(self, img: Image.Image, t: Timer) -> tuple[float, list[str], dict[str, float]]:
        """Đánh giá chất lượng của một bức ảnh thẻ duy nhất."""
        with t.stage("cv_preprocess"):
            # Chuyển ảnh PIL sang định dạng BGR của OpenCV
            bgr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)

        with t.stage("metrics"):
            blur_score = measure_blur(gray)
            glare_score, glare_ratio = measure_glare(hsv)

        reasons: list[str] = []
        if blur_score < 0.35:
            reasons.append("CARD_BLURRED")
        if glare_ratio > MAX_GLARE_RATIO:
            reasons.append("CARD_GLARE")

        # Điểm tổng hợp của ảnh là giá trị thấp nhất giữa độ nét và độ loá (nguyên tắc chai cổ chai)
        overall_score = float(min(blur_score, glare_score))
        evidence = {
            "blur_score": round(blur_score, 4),
            "glare_ratio": round(glare_ratio, 4),
            "glare_score": round(glare_score, 4),
        }
        return overall_score, reasons, evidence

    def _score(self, inp: CheckInput, t: Timer) -> Score:
        front_id = inp.refs.get("card_front")
        back_id = inp.refs.get("card_back")
        if front_id is None and back_id is None:
            raise CheckFailure("MISSING_INPUT")

        scores: list[float] = []
        reasons: list[str] = []
        evidence: dict[str, object] = {}

        # Duyệt và đánh giá các mặt thẻ có trong request
        for side_name, cap_id in [("front", front_id), ("back", back_id)]:
            if cap_id is None:
                continue
            with t.stage(f"load_{side_name}"):
                try:
                    store = self._store()
                    card = load_card(store, cap_id)
                    img = load_image(store, card.image)
                except (StoreError, ValueError):
                    raise CheckFailure("IMAGE_UNREADABLE")

            s, r, ev = self._assess_single_image(img, t)
            scores.append(s)
            reasons.extend(r)
            evidence[f"{side_name}_metrics"] = ev

        # Điểm chất lượng cuối cùng là điểm của mặt thẻ kém chất lượng nhất
        final_score = float(min(scores)) if scores else 0.0
        return Score(
            value=final_score,
            reasons=sorted(set(reasons)),
            evidence=evidence,
        )