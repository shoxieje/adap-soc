"""Document family/side recognition. Support is independent of authenticity.

DOC-1 recognizes our watermarked demo layout (front/back) versus other documents.
Low confidence abstains; a missing/corrupt model is an error, never unsupported.
"""

from collections.abc import Callable, Sequence

import numpy as np

from ekyc.checks.base import CheckFailure, check_result
from ekyc.checks.document.type_features import CLASSES, prepare_input
from ekyc.checks.images import load_image
from ekyc.checks.person.faces import OnnxSession, onnx_session
from ekyc.checks.pinned import PinnedModel
from ekyc.contracts.capture import CardSide
from ekyc.contracts.check import CheckInput, CheckResult, CheckStatus
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.storage.captures import load_card
from ekyc.storage.store import ImageStore, StoreError, open_store
from ekyc.timing import Timer


def classify_document(
    probabilities: Sequence[float],
    side: CardSide,
    cfg: CheckThreshold,
) -> tuple[CheckStatus, str]:
    p = np.asarray(probabilities, dtype=np.float64)
    if (
        p.shape != (len(CLASSES),)
        or not np.isfinite(p).all()
        or np.any(p < 0)
        or np.any(p > 1)
        or not np.isclose(p.sum(), 1, atol=1e-4)
    ):
        return "error", "MODEL_OUTPUT_INVALID"
    if cfg.threshold is None:
        return "error", "THRESHOLD_NOT_SET"
    label = int(p.argmax())
    if p[label] < cfg.threshold:
        return "grey", "DOCUMENT_UNCERTAIN"
    if label == 2:
        return "fail", "DOCUMENT_UNSUPPORTED"
    if CLASSES[label] != f"specimen_{side}":
        return "fail", "WRONG_DOCUMENT_SIDE"
    return "pass", "DOCUMENT_SUPPORTED"


DOC_MODEL: PinnedModel[OnnxSession] = PinnedModel.from_registry("DOC-1", onnx_session)


class DocumentType:
    name = "document_type"
    number = 13  # document support/side; not a fraud check

    def __init__(
        self,
        model: PinnedModel[OnnxSession] = DOC_MODEL,
        store: Callable[[], ImageStore] = open_store,
    ) -> None:
        self._model, self._store = model, store
        self.model_version = model.version

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        t = Timer()
        evidence: dict[str, object] = {}
        statuses: list[CheckStatus] = []
        reasons: list[str] = []
        confidences: list[float] = []
        try:
            store = self._store()
            for side in ("front", "back"):
                ref = inp.refs.get(f"card_{side}")
                if ref is None:
                    continue
                with t.stage("load"):
                    card = load_card(store, ref)
                    if card.side != side:
                        raise CheckFailure("CAPTURE_SIDE_MISMATCH")
                    image = load_image(store, card.image)
                with t.stage("preprocess"):
                    blob = prepare_input(image)[None]
                session = self._model.get(t)
                with t.stage("infer"):
                    (output,) = session.run(None, {session.get_inputs()[0].name: blob})
                    p = np.asarray(output, dtype=np.float32).reshape(-1)
                status, reason = classify_document(p.tolist(), card.side, cfg)
                statuses.append(status)
                if status != "pass":
                    reasons.append(reason)
                if status == "error":
                    raise CheckFailure(reason)
                # The scalar is support for the expected side: a confident other-document
                # prediction must not look like a high "higher_is_safer" score to a reviewer.
                confidences.append(float(p[0 if card.side == "front" else 1]))
                evidence[side] = {
                    "label": CLASSES[int(p.argmax())],
                    "confidence": float(p.max()),
                    "status": status,
                    "code": reason,
                }
            if not statuses:
                raise CheckFailure("MISSING_INPUT")
        except (CheckFailure, StoreError, ValueError) as error:
            return check_result(
                self.name,
                cfg,
                t,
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
        # Uncertainty takes precedence: replacing a document cannot fix an inconclusive side.
        status = (
            "grey" if "grey" in statuses else "fail" if "fail" in statuses else "pass"
        )
        return check_result(
            self.name,
            cfg,
            t,
            status=status,
            score=min(confidences),
            reasons=sorted(set(reasons)),
            evidence=evidence,
            model_version=self.model_version,
        )
