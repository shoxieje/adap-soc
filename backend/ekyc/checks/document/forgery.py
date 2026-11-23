"""Check #4: Document forgery and recapture detection (architecture §4, Check #4).

Uses the fine-tuned EfficientNet-B0 classifier (FRG-1):
- Predicts probabilities for 3 classes: ("genuine", "recapture", "edit")
- Input: full-resolution straightened card (768 x 480), ImageNet-normalized.
- Score: 1 - P(genuine) in [0, 1] (direction: higher_is_riskier).
- Evaluates both card front and back: final score = max(front, back).
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any
import numpy as np
import onnxruntime as ort
from PIL import Image

from ekyc.checks.base import CheckFailure, Score, ScoredCheck
from ekyc.checks.document.forgery_features import (
    CLASSES,
    attack_score,
    model_input,
    straighten,
)
from ekyc.checks.images import load_image
from ekyc.checks.pinned import PinnedModel
from ekyc.contracts.check import CheckInput
from ekyc.storage.captures import load_card
from ekyc.storage.store import ImageStore, StoreError, open_store
from ekyc.timing import Timer


def onnx_session(path: Path) -> ort.InferenceSession:
    """Khởi tạo ONNX Runtime session tối ưu cho CPU inference."""
    opts = ort.SessionOptions()
    opts.inter_op_num_threads = 1
    opts.intra_op_num_threads = 2
    return ort.InferenceSession(
        str(path), sess_options=opts, providers=["CPUExecutionProvider"]
    )


# Nạp mô hình theo chuẩn PinnedModel đối chiếu mã hash SHA-256 từ models.yaml
FRG_MODEL: PinnedModel[ort.InferenceSession] = PinnedModel.from_registry(
    "FRG-1", onnx_session
)


class Forgery(ScoredCheck):
    name = "forgery"
    number = 4

    def __init__(
        self,
        model: PinnedModel[ort.InferenceSession] = FRG_MODEL,
        store: Callable[[], ImageStore] = open_store,
    ) -> None:
        self._model = model
        self._store = store
        self.model_version = model.version

    def predict_probs(self, card_img: Image.Image, t: Timer) -> np.ndarray:
        """Dự đoán phân phối xác suất 3 lớp [genuine, recapture, edit] của một mặt thẻ."""
        with t.stage("preprocess"):
            # Nắn thẳng thẻ về tỷ lệ chuẩn 768 x 480
            straight_card = straighten(card_img)
            # Chuẩn hoá ImageNet tạo tensor (3, 480, 768) float32
            tensor = model_input(straight_card)
            # Thêm chiều batch: (1, 3, 480, 768)
            blob = tensor[np.newaxis, ...]

        # Nạp session qua PinnedModel (lần gọi đầu tiên kiểm tra SHA-256)
        session = self._model.get(t)

        with t.stage("infer"):
            input_name = session.get_inputs()[0].name
            (outputs,) = session.run(None, {input_name: blob})
            logits = np.asarray(outputs, dtype=np.float32).reshape(-1)

            # Áp dụng Softmax nếu model trả về logits thô
            if not np.isclose(np.sum(logits), 1.0, atol=1e-2):
                exp_logits = np.exp(logits - np.max(logits))
                probs = exp_logits / np.sum(exp_logits)
            else:
                probs = logits

        return probs

    def _score(self, inp: CheckInput, t: Timer) -> Score:
        front_id = inp.refs.get("card_front")
        back_id = inp.refs.get("card_back")
        if front_id is None and back_id is None:
            raise CheckFailure("MISSING_INPUT")

        scores: list[float] = []
        reasons: list[str] = []
        evidence: dict[str, Any] = {"classes": list(CLASSES)}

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

            probs = self.predict_probs(img, t)
            # attack_score = 1 - P(genuine)
            side_risk = attack_score(probs)
            scores.append(side_risk)

            predicted_class = CLASSES[int(np.argmax(probs))]
            if predicted_class == "recapture":
                reasons.append("RECAPTURE_SUSPECTED")
            elif predicted_class == "edit":
                reasons.append("EDIT_SUSPECTED")

            evidence[f"{side_name}_risk"] = round(side_risk, 4)
            evidence[f"{side_name}_probs"] = {
                cls: round(float(p), 4) for cls, p in zip(CLASSES, probs)
            }

        # Điểm rủi ro cuối cùng là giá trị lớn nhất giữa hai mặt (Nguyên tắc rủi ro cực đại)
        final_risk = float(max(scores)) if scores else 0.0

        if final_risk > 0.50:
            reasons.append("FORGED_DOCUMENT")

        return Score(
            value=float(np.clip(final_risk, 0.0, 1.0)),
            reasons=sorted(set(reasons)),
            evidence=evidence,
        )