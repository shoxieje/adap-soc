"""The `faceembedding` table as #9's `FaceIndex` (ekyc.checks.person.duplicate).

Exact cosine search within one `source` and model version (see `FaceEmbedding`). Enrolling adds
a row to the request's session and does not commit: the caller's transaction (an idempotent
write, D-039) commits it with the check runs. Enrolling a capture again (a re-run after the
applicant corrects the ID number, D-034) updates its case and ID-number hash.

The session is the request's and is not thread-safe: while checks run in parallel threads
(D-043), give #9 its own session or serialise its calls.
"""

import uuid

import numpy as np
from sqlalchemy import Float
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, or_, select

from app.models import FaceEmbedding, get_datetime_utc
from ekyc.checks.person.duplicate import Neighbour
from ekyc.storage.fields import id_number_hash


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
