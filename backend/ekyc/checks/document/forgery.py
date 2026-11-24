"""Check #4: Document forgery and recapture detection (architecture §4, Check #4).

Uses the fine-tuned EfficientNet-B0 classifier (FRG-1):
- Predicts calibrated probabilities for 3 classes: ("genuine", "recapture", "edit").
- Detects and straightens the card quad to 768 x 480 (`forgery_features.straighten`)
  so serving matches training on uncropped camera frames (D-033, D-038).
- Score: 1 - P(genuine) in [0, 1] (direction: higher_is_riskier).
- Evaluates both card front and back: final score = max(front, back).
- Thresholds and forgery reason codes come strictly from `cfg: CheckThreshold`.
"""

from collections.abc import Callable
from typing import Any

import numpy as np
import numpy.typing as npt
import onnxruntime as ort
from PIL import Image

from ekyc.checks.base import (
    CheckFailure,
    Score,
    ScoredCheck,
    check_result,
    status_from_score,
)
from ekyc.checks.document.card_detect import detect_card
from ekyc.checks.document.forgery_features import (
    CLASSES,
    Quad,
    attack_score,
    model_input,
    straighten,
)
from ekyc.checks.images import load_image
from ekyc.checks.person.faces import onnx_session
from ekyc.checks.pinned import PinnedModel
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.storage.captures import load_card
from ekyc.storage.store import ImageStore, StoreError, open_store
from ekyc.timing import Timer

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

    def predict_probs(
        self, card_img: Image.Image, t: Timer, *, quad: Quad | None = None
    ) -> npt.NDArray[np.float32]:
        """Predict 3-class probabilities [genuine, recapture, edit] for one card side."""
        with t.stage("card_detect"):
            detected_quad = quad if quad is not None else detect_card(card_img).quad

        with t.stage("preprocess"):
            straight_card = straighten(card_img, detected_quad)
            tensor = model_input(straight_card)
            blob = tensor[np.newaxis, ...]

        session = self._model.get(t)

        with t.stage("infer"):
            input_name = session.get_inputs()[0].name
            (outputs,) = session.run(None, {input_name: blob})
            raw: npt.NDArray[np.float32] = np.asarray(
                outputs, dtype=np.float32
            ).reshape(-1)

            if not np.isclose(float(np.sum(raw)), 1.0, atol=1e-2):
                shifted = raw - float(np.max(raw))
                exp_raw = np.exp(shifted)
                probs: npt.NDArray[np.float32] = (
                    exp_raw / float(np.sum(exp_raw))
                ).astype(np.float32)
            else:
                probs = raw

        return probs

    def _score(self, inp: CheckInput, t: Timer) -> Score:
        front_id = inp.refs.get("card_front")
        back_id = inp.refs.get("card_back")
        if front_id is None and back_id is None:
            raise CheckFailure("MISSING_INPUT")

        store = self._store()
        scores: list[float] = []
        predicted_attacks: list[str] = []
        evidence: dict[str, Any] = {"classes": list(CLASSES)}

        for side_name, cap_id in (("front", front_id), ("back", back_id)):
            if cap_id is None:
                continue
            with t.stage(f"load_{side_name}"):
                try:
                    card = load_card(store, cap_id)
                    img = load_image(store, card.image)
                except StoreError, ValueError:
                    raise CheckFailure("IMAGE_UNREADABLE")

            probs = self.predict_probs(img, t)
            side_risk = attack_score(probs)
            scores.append(side_risk)

            predicted_class = CLASSES[int(np.argmax(probs))]
            if predicted_class == "recapture":
                predicted_attacks.append("RECAPTURE_SUSPECTED")
            elif predicted_class == "edit":
                predicted_attacks.append("EDIT_SUSPECTED")

            evidence[f"{side_name}_risk"] = round(side_risk, 4)
            evidence[f"{side_name}_probs"] = {
                cls: round(float(p), 4) for cls, p in zip(CLASSES, probs, strict=True)
            }

        final_risk = float(max(scores)) if scores else 0.0
        evidence["_predicted_attacks"] = sorted(set(predicted_attacks))
        return Score(
            value=float(np.clip(final_risk, 0.0, 1.0)),
            reasons=[],
            evidence=evidence,
        )

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        """Score forgery risk and emit reasons strictly from `cfg`."""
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
        predicted_attacks: list[str] = evidence.pop("_predicted_attacks", [])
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
        if status in ("fail", "hard_fail"):
            reasons.append("FORGED_DOCUMENT")
            reasons.extend(predicted_attacks)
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
