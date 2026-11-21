"""#9 duplicate face: is the still's face already enrolled under another ID number?

The check embeds the still (ArcFace, as #5), asks the `FaceIndex` for the nearest face enrolled
by another case under a different ID number (a returning applicant with the same number is not
a duplicate identity) with the same model version, then enrols this one. Score = that
neighbour's cosine, clamped at 0 (higher is riskier); the lines are chosen on tuning identities
(D-044, FACE-1/r01, r02).

The index is the `faceembedding` table (`app/face_index.py`). The service opens it for one run
with `face_index_scope(...)`, the way `trace_scope` carries the trace id; without one the
check returns `error` (FACE_INDEX_UNAVAILABLE), never a pass.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from ekyc.checks.base import CheckFailure, Score, ScoredCheck
from ekyc.checks.images import load_image
from ekyc.checks.person.faces import FaceEngine, InsightFace
from ekyc.contracts.check import CheckInput
from ekyc.storage.captures import load_liveness
from ekyc.storage.store import ImageStore, StoreError, open_store
from ekyc.timing import Timer


@dataclass(frozen=True)
class Neighbour:
    case_id: str
    cosine: float


class FaceIndex(Protocol):
    def nearest(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        exclude_case: str,
        id_number: str | None,
    ) -> Neighbour | None:
        """The closest face enrolled with `model_version` by another case, leaving out faces
        enrolled under `id_number` (when both sides have one); None if there is none."""
        ...

    def enrol(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        case_id: str,
        capture_id: str,
        id_number: str | None,
    ) -> None:
        """Store the face; enrolling one capture twice keeps one row."""
        ...


_index: ContextVar[FaceIndex | None] = ContextVar("face_index", default=None)


@contextmanager
def face_index_scope(index: FaceIndex | None) -> Iterator[None]:
    token = _index.set(index)
    try:
        yield
    finally:
        _index.reset(token)


class DuplicateFace(ScoredCheck):
    name = "duplicate_face"
    number = 9

    def __init__(
        self,
        engine: FaceEngine | None = None,
        store: Callable[[], ImageStore] = open_store,
    ) -> None:
        self._engine = engine or InsightFace(input_size=320)
        self._store = store
        self.model_version = self._engine.version

    def _score(self, inp: CheckInput, t: Timer) -> Score:
        clip_id = inp.refs.get("liveness_capture")
        if clip_id is None:
            raise CheckFailure("MISSING_INPUT")
        index = _index.get()
        if index is None:
            raise CheckFailure("FACE_INDEX_UNAVAILABLE")
        with t.stage("load"):
            try:
                store = self._store()
                still = load_image(store, load_liveness(store, clip_id).still)
            except StoreError, ValueError:
                raise CheckFailure("IMAGE_UNREADABLE")
        faces = self._engine.detect(still, t)
        if not faces:
            raise CheckFailure("NO_FACE")
        emb = self._engine.embed(still, faces[0], t)
        id_number = inp.fields.get("id_number") or None
        with t.stage("search"):
            near = index.nearest(
                emb,
                model_version=self.model_version,
                exclude_case=inp.subject_id,
                id_number=id_number,
            )
            index.enrol(
                emb,
                model_version=self.model_version,
                case_id=inp.subject_id,
                capture_id=clip_id,
                id_number=id_number,
            )
        if near is None:
            return Score(value=0.0, evidence={"nearest_case": None})
        return Score(
            value=max(0.0, near.cosine),
            evidence={
                "nearest_case": near.case_id,
                "cosine": round(near.cosine, 4),
            },
        )
