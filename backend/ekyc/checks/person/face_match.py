"""#5 face match: the portrait on the card front against the still from the liveness clip.

Score = the ArcFace cosine of the two faces, clamped at 0 (a negative cosine is as far apart as
0). The threshold is chosen on the Vietnamese tuning identities (D-044, FACE-1/r02).

The card photo is the full camera frame (D-033). If it shows more than one face, the check
cannot tell the portrait from the applicant's own face behind the card, and a match against
the live face would be worthless, so it returns `error` (MULTIPLE_FACES_ON_CARD) for a reviewer.
"""

from collections.abc import Callable

from ekyc.checks.base import CheckFailure, Score, ScoredCheck
from ekyc.checks.images import load_image
from ekyc.checks.person.faces import FaceEngine, InsightFace, cosine
from ekyc.contracts.check import CheckInput
from ekyc.storage.captures import load_card, load_liveness
from ekyc.storage.store import ImageStore, StoreError, open_store
from ekyc.timing import Timer


class FaceMatch(ScoredCheck):
    name = "face_match"
    number = 5

    def __init__(
        self,
        engine: FaceEngine | None = None,
        store: Callable[[], ImageStore] = open_store,
    ) -> None:
        self._engine = engine or InsightFace(input_size=640)  # the portrait is small
        self._store = store
        self.model_version = self._engine.version

    def _score(self, inp: CheckInput, t: Timer) -> Score:
        card_id = inp.refs.get("card_front")
        clip_id = inp.refs.get("liveness_capture")
        if card_id is None or clip_id is None:
            raise CheckFailure("MISSING_INPUT")
        with t.stage("load"):
            try:
                store = self._store()
                card = load_card(store, card_id)
                clip = load_liveness(store, clip_id)
            except StoreError, ValueError:
                raise CheckFailure("IMAGE_UNREADABLE")
            card_img = load_image(store, card.image)
            still = load_image(store, clip.still)
        card_faces = self._engine.detect(card_img, t)
        if not card_faces:
            raise CheckFailure("NO_FACE_ON_CARD")
        if len(card_faces) > 1:
            raise CheckFailure("MULTIPLE_FACES_ON_CARD")
        still_faces = self._engine.detect(still, t)
        if not still_faces:
            raise CheckFailure("NO_FACE")
        a = self._engine.embed(card_img, card_faces[0], t)
        b = self._engine.embed(still, still_faces[0], t)
        sim = cosine(a, b)
        return Score(
            value=max(0.0, sim),
            evidence={
                "card_capture": card_id,
                "liveness_capture": clip_id,
                "cosine": round(sim, 4),
                "card_face_px": round(card_faces[0].box[2] - card_faces[0].box[0]),
            },
        )
