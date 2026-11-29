"""The `faceembedding` table as #9's `FaceIndex` (ekyc.checks.person.duplicate).

`SqlFaceIndex` is exact cosine search and enrolment within one `source` and model version (see
`FaceEmbedding`), in a session it is given; enrolling a capture again (a retried #9, or a re-run
after the applicant corrects the ID number, D-034) updates its case and ID-number hash.

`LockedFaceIndex` is the one the app's runs use: each search and its enrolment run in one
transaction of their own under `lock_face_index`, so two workers checking two cases with the
same face at the same time cannot each search before the other has enrolled. The enrolment
commits there, not with #9's `CheckRun`: a retried #9 enrols the same capture again (one row),
and one whose first attempt recorded `error` still leaves the face enrolled, for later cases
to find.
"""

import uuid
from collections.abc import Callable

import numpy as np
from sqlalchemy import Float, text
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, or_, select

from app.models import FaceEmbedding, get_datetime_utc
from ekyc.checks.person.duplicate import Neighbour
from ekyc.storage.fields import id_number_hash

# Every #9 search-and-enrol, in every worker, runs under this one advisory lock.
FACE_INDEX_LOCK = 0x6661_6365_5F69_6478  # b"face_idx"
# A holder that never commits must not stop every other case: past this the search raises,
# #9 crashes into `error` and the case goes to review.
LOCK_TIMEOUT = "10s"


def lock_face_index(session: Session) -> None:
    """Take the face-index lock for the session's transaction (released at its end)."""
    conn = session.connection()
    conn.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'"))
    conn.execute(
        text("SELECT pg_advisory_xact_lock(:key)").bindparams(key=FACE_INDEX_LOCK)
    )


class SqlFaceIndex:
    def __init__(
        self, session: Session, *, owner_id: uuid.UUID | None, source: str, key: str
    ) -> None:
        """`key` is IMAGE_STORE_KEY: ID numbers are stored as keyed hashes only."""
        self.session, self.owner_id, self.source, self.key = (
            session,
            owner_id,
            source,
            key,
        )

    def _hash(self, id_number: str | None) -> str | None:
        return id_number_hash(self.key, id_number) if id_number else None

    def nearest(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        exclude_case: str,
        id_number: str | None,
    ) -> Neighbour | None:
        # pgvector's cosine distance operator; the list binds as the column's vector type
        distance = col(FaceEmbedding.embedding).op("<=>", return_type=Float)(
            embedding.tolist()
        )
        q = select(FaceEmbedding.case_id, distance.label("d")).where(
            FaceEmbedding.source == self.source,
            FaceEmbedding.model_version == model_version,
            FaceEmbedding.case_id != exclude_case,
        )
        own = self._hash(id_number)
        if own is not None:  # the same ID number again is a returning applicant
            q = q.where(
                or_(
                    col(FaceEmbedding.id_number_hash).is_(None),
                    FaceEmbedding.id_number_hash != own,
                )
            )
        row = self.session.exec(q.order_by(distance).limit(1)).first()
        if row is None:
            return None
        case_id, d = row
        return Neighbour(case_id=case_id, cosine=1.0 - float(d))

    def enrol(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        case_id: str,
        capture_id: str,
        id_number: str | None,
    ) -> None:
        self.session.exec(
            insert(FaceEmbedding)
            .values(
                id=uuid.uuid4(),
                case_id=case_id,
                owner_id=self.owner_id,
                capture_id=capture_id,
                source=self.source,
                id_number_hash=self._hash(id_number),
                embedding=embedding.tolist(),
                model_version=model_version,
                created_at=get_datetime_utc(),  # a core insert skips default_factory
            )
            .on_conflict_do_update(
                index_elements=["capture_id", "model_version"],
                set_={"case_id": case_id, "id_number_hash": self._hash(id_number)},
            )
        )


class LockedFaceIndex:
    """#9's `FaceIndex` for one run: `search_and_enrol` in its own short transaction under the
    face-index lock. The lock lives only inside that call: a failure rolls it back with the
    transaction."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        *,
        owner_id: uuid.UUID | None,
        source: str,
        key: str,
    ) -> None:
        self._session_factory = session_factory
        self.owner_id, self.source, self.key = owner_id, source, key

    def search_and_enrol(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        case_id: str,
        capture_id: str,
        id_number: str | None,
    ) -> Neighbour | None:
        with self._session_factory() as session:
            lock_face_index(session)
            index = SqlFaceIndex(
                session, owner_id=self.owner_id, source=self.source, key=self.key
            )
            near = index.nearest(
                embedding,
                model_version=model_version,
                exclude_case=case_id,
                id_number=id_number,
            )
            index.enrol(
                embedding,
                model_version=model_version,
                case_id=case_id,
                capture_id=capture_id,
                id_number=id_number,
            )
            session.commit()
        return near
