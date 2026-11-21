import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pgvector.sqlalchemy import Vector
from pydantic import EmailStr, model_validator
from sqlalchemy import JSON, Column, DateTime, Index, LargeBinary, UniqueConstraint
from sqlmodel import Field, SQLModel

from ekyc.contracts.check import CheckResult


def get_datetime_utc() -> datetime:
    return datetime.now(UTC)


class Role(StrEnum):
    """Who the account is (D-037). An admin is a reviewer with `is_superuser`."""

    applicant = "applicant"
    reviewer = "reviewer"


# Shared properties
class UserBase(SQLModel):
    email: EmailStr = Field(unique=True, index=True, max_length=255)
    is_active: bool = True
    role: Role = Role.applicant
    is_superuser: bool = False  # admin: manages users and setup; must be a reviewer
    full_name: str | None = Field(default=None, max_length=255)


# Properties to receive via API on creation
class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128)

    @model_validator(mode="after")
    def admin_is_a_reviewer(self) -> UserCreate:
        if self.is_superuser and self.role is not Role.reviewer:
            raise ValueError("An admin must be a reviewer")
        return self


class UserRegister(SQLModel):
    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=255)


# Properties to receive via API on update, all are optional
class UserUpdate(SQLModel):
    email: EmailStr | None = Field(default=None, max_length=255)
    is_active: bool | None = None
    role: Role | None = None
    is_superuser: bool | None = None
    full_name: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=128)


class UserUpdateMe(SQLModel):
    full_name: str | None = Field(default=None, max_length=255)
    email: EmailStr | None = Field(default=None, max_length=255)


class UpdatePassword(SQLModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


# Database model, database table inferred from class name
class User(UserBase, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    hashed_password: str
    created_at: datetime | None = Field(default_factory=get_datetime_utc)


# Properties to return via API, id is always required
class UserPublic(UserBase):
    id: uuid.UUID
    created_at: datetime | None = None


class UsersPublic(SQLModel):
    data: list[UserPublic]
    count: int


class CaptureKind(StrEnum):
    card_front = "card_front"
    card_back = "card_back"
    liveness = "liveness"


class Capture(SQLModel, table=True):
    """Which captures an applicant uploaded. The record itself (`CardCapture` or
    `LivenessCapture`) and its images are in the encrypted image store under the same id."""

    id: str = Field(primary_key=True, max_length=32)  # the capture_id
    owner_id: uuid.UUID = Field(
        foreign_key="user.id", nullable=False, ondelete="CASCADE", index=True
    )
    kind: CaptureKind
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )


class LivenessSession(SQLModel, table=True):
    """One liveness challenge (D-035). The id is the nonce; it is consumed by the first
    upload, accepted or not."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    owner_id: uuid.UUID = Field(
        foreign_key="user.id", nullable=False, ondelete="CASCADE", index=True
    )
    # [{"action": "turn_left", "gap_ms": 700}, ..., {"action": "straight", "gap_ms": 0}]
    challenge: list[dict[str, str | int]] = Field(
        sa_column=Column(JSON, nullable=False)
    )
    cap_ms: int
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )
    consumed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    capture_id: str | None = Field(default=None, max_length=32)
    rejection: str | None = Field(default=None, max_length=64)  # CaptureRejected.code


class ChallengeStepPublic(SQLModel):
    action: str
    gap_ms: int


class LivenessSessionPublic(SQLModel):
    nonce: uuid.UUID
    challenge: list[ChallengeStepPublic]
    cap_ms: int


class CapturePublic(SQLModel):
    capture_id: str
    kind: CaptureKind


# Generic message
class Message(SQLModel):
    message: str


# JSON payload containing access token
class Token(SQLModel):
    access_token: str
    token_type: str = "bearer"


# Contents of JWT token
class TokenPayload(SQLModel):
    sub: str | None = None


class NewPassword(SQLModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class IdempotencyRecord(SQLModel, table=True):
    """One write done once (D-039): the answer a retry with the same key gets back.
    Written only through `app.api.idempotency.once()`."""

    owner_id: uuid.UUID = Field(
        foreign_key="user.id", primary_key=True, ondelete="CASCADE"
    )
    scope: str = Field(
        primary_key=True, max_length=64
    )  # the action, e.g. "capture.card"
    key: str = Field(primary_key=True, max_length=128)
    request_hash: str = Field(max_length=64)  # sha256 hex of the request
    status_code: int | None = None  # null only inside the claiming transaction
    response: dict[str, Any] | list[Any] | None = Field(
        default=None, sa_column=Column(JSON)
    )
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )


class CaseKind(StrEnum):
    onboarding = "onboarding"
    transaction_alert = "transaction_alert"


class CaseStatus(StrEnum):
    open = "open"
    in_review = "in_review"
    decided = "decided"


class ApplicantProfile(SQLModel, table=True):
    __tablename__ = "ekyc_applicant_profile"

    applicant_id: str = Field(primary_key=True, max_length=64)
    user_id: uuid.UUID = Field(foreign_key="user.id", nullable=False, index=True)
    id_number_hash: str | None = Field(default=None, max_length=64)
    face_embedding_ref: str | None = Field(default=None, max_length=256)
    sessions: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False, default=list),
    )
    attempts: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False, default=list),
    )
    decision_ids: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSON, nullable=False, default=list),
    )
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )


# ---- Check runs (M1 data model) -----------------------------------------------------------
# `case_id` is a plain string until the `case` table exists (M2); then it becomes a foreign key.
# `source` keeps live, batch and eval runs apart: "app", "batch:<run_id>", "eval". Batch and
# eval runs have no applicant account, so `owner_id` is null there (always set for "app").


class CheckRun(SQLModel, table=True):
    """One run of one check, never updated: a retake or a re-run is a new row. Holds every
    field of the CheckResult (`to_check_result()` gives it back exactly) plus the thresholds
    that applied, where and when it ran, and a hash the audit log chains."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    case_id: str = Field(max_length=64, index=True)
    owner_id: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", ondelete="CASCADE", index=True
    )
    source: str = Field(max_length=64)
    trace_id: str = Field(max_length=32, index=True)
    check_name: str = Field(max_length=32)
    # the capture ids it read; the OCR fields are in `input_hash` only, never in clear
    input_refs: dict[str, str] = Field(sa_column=Column(JSON, nullable=False))
    input_hash: str = Field(max_length=64)
    status: str = Field(max_length=16)
    score: float | None = None
    direction: str = Field(max_length=24)
    threshold: float | None = None
    grey_lo: float | None = None
    grey_hi: float | None = None
    hard_threshold: float | None = None
    reasons: list[str] = Field(sa_column=Column(JSON, nullable=False))
    evidence: dict[str, Any] = Field(sa_column=Column(JSON, nullable=False))
    model_version: str = Field(max_length=64)
    latency_ms: int
    timings_ms: dict[str, int] = Field(sa_column=Column(JSON, nullable=False))
    cold_start: bool  # a model was loaded during this run (`model_load` in timings_ms)
    content_hash: str = Field(max_length=64)
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )

    def to_check_result(self) -> CheckResult:
        """Validated, so a status or direction the contract does not know fails loudly."""
        grey = (
            (self.grey_lo, self.grey_hi)
            if self.grey_lo is not None and self.grey_hi is not None
            else None
        )
        return CheckResult.model_validate(
            {
                "check": self.check_name,
                "score": self.score,
                "direction": self.direction,
                "threshold": self.threshold,
                "grey_zone": grey,
                "status": self.status,
                "reasons": self.reasons,
                "evidence": self.evidence,
                "model_version": self.model_version,
                "latency_ms": self.latency_ms,
                "timings_ms": self.timings_ms,
            }
        )


class CardField(SQLModel, table=True):
    """One field #2 read from one card side, encrypted (`ekyc.storage.fields.FieldCipher`,
    bound to the row, the field and the column). The applicant's correction (D-034) sits next to the OCR value,
    never in its place."""

    __table_args__ = (UniqueConstraint("check_run_id", "field"),)

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    case_id: str = Field(max_length=64, index=True)
    owner_id: uuid.UUID = Field(
        foreign_key="user.id", nullable=False, ondelete="CASCADE", index=True
    )
    capture_id: str = Field(foreign_key="capture.id", max_length=32, ondelete="CASCADE")
    check_run_id: uuid.UUID = Field(foreign_key="checkrun.id", ondelete="CASCADE")
    field: str = Field(max_length=32)  # a CardFields key, e.g. "id_number"
    ocr_value: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
    ocr_confidence: float
    corrected_value: bytes | None = Field(default=None, sa_column=Column(LargeBinary))
    corrected_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )


class AuditEvent(SQLModel, table=True):
    __tablename__ = "ekyc_audit_event"

    seq: int = Field(primary_key=True)
    at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )
    actor: str = Field(max_length=128)
    type: str = Field(max_length=128)
    payload_ref: str = Field(max_length=256)
    prev_hash: str = Field(max_length=64)
    hash: str = Field(max_length=64, unique=True, index=True)


class Case(SQLModel, table=True):
    __tablename__ = "ekyc_case"

    case_id: str = Field(primary_key=True, max_length=64)
    kind: CaseKind
    status: CaseStatus
    opened_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )
    applicant_id: str | None = Field(
        default=None,
        foreign_key="ekyc_applicant_profile.applicant_id",
        max_length=64,
        index=True,
    )
    alert_id: str | None = Field(default=None, max_length=64)
    assigned_to: uuid.UUID | None = Field(default=None, foreign_key="user.id")
    decision_id: str | None = Field(default=None, max_length=64)


FACE_EMBEDDING_DIM = 512  # ArcFace (buffalo_l)


class FaceEmbedding(SQLModel, table=True):
    """A face embedding #9 duplicate face enrolled from a liveness capture's still. Searched by
    cosine within one `source` and one `model_version`; `id_number_hash` tells "same face,
    different ID". `capture_id` is the capture it came from, a plain id: batch and eval runs
    have no `capture` row. One row per capture and model."""

    # Exact search, no ANN index: an HNSW index filters `source` / `model_version` after its
    # candidate scan and can miss a duplicate once other sources dominate. Exact is fine at
    # MVP size (a few thousand rows); revisit with pgvector iterative scans if it grows.
    __table_args__ = (
        Index("ix_faceembedding_source_model", "source", "model_version"),
        UniqueConstraint("capture_id", "model_version"),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    case_id: str = Field(max_length=64, index=True)
    owner_id: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", ondelete="CASCADE", index=True
    )
    capture_id: str = Field(max_length=32)
    source: str = Field(max_length=64)
    id_number_hash: str | None = Field(default=None, max_length=64)
    embedding: list[float] = Field(
        sa_column=Column(Vector(FACE_EMBEDDING_DIM), nullable=False)
    )
    model_version: str = Field(max_length=64)
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )
