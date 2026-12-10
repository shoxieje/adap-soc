import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pgvector.sqlalchemy import Vector
from pydantic import BaseModel, ConfigDict, EmailStr, field_validator
from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlmodel import Field, SQLModel

from app.core.email_validation import validate_email_address
from app.core.password_validation import (
    normalize_full_name,
    validate_password_strength,
)
from ekyc.contracts.admission import CardAdmission
from ekyc.contracts.alert import Alert, AlertExplanation, InvestigationNote
from ekyc.contracts.audit import AuditEvent
from ekyc.contracts.case import Case
from ekyc.contracts.check import CheckResult
from ekyc.contracts.decision import Decision


def get_datetime_utc() -> datetime:
    return datetime.now(UTC)


class Role(StrEnum):
    """Who the account is (D-037): an applicant, or a reviewer (every staff member)."""

    applicant = "applicant"
    reviewer = "reviewer"


# Shared properties
class UserBase(SQLModel):
    email: EmailStr = Field(unique=True, index=True, max_length=255)
    is_active: bool = True
    role: Role = Role.applicant
    full_name: str | None = Field(default=None, max_length=255)


# Properties to receive via API on creation
class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def _validate_email(cls, value: Any) -> Any:
        return validate_email_address(value)

    @field_validator("password")
    @classmethod
    def _validate_password(cls, value: str) -> str:
        return validate_password_strength(value)

    @field_validator("full_name", mode="before")
    @classmethod
    def _validate_full_name(cls, value: Any) -> str | None:
        return normalize_full_name(value)


class UserRegister(SQLModel):
    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=255)

    @field_validator("email", mode="before")
    @classmethod
    def _validate_email(cls, value: Any) -> Any:
        return validate_email_address(value)

    @field_validator("password")
    @classmethod
    def _validate_password(cls, value: str) -> str:
        return validate_password_strength(value)

    @field_validator("full_name", mode="before")
    @classmethod
    def _validate_full_name(cls, value: Any) -> str | None:
        return normalize_full_name(value, reject_blank=True)


# Properties to receive via API on update, all are optional
class UserUpdate(SQLModel):
    email: EmailStr | None = Field(default=None, max_length=255)
    is_active: bool | None = None
    role: Role | None = None
    full_name: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def _validate_email(cls, value: Any) -> Any:
        if value is None:
            return None
        return validate_email_address(value)

    @field_validator("password")
    @classmethod
    def _validate_password(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_password_strength(value)

    @field_validator("full_name", mode="before")
    @classmethod
    def _validate_full_name(cls, value: Any) -> str | None:
        return normalize_full_name(value)


class UserUpdateMe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, max_length=255)

    @field_validator("full_name", mode="before")
    @classmethod
    def _validate_full_name(cls, value: Any) -> str | None:
        return normalize_full_name(value)


class UpdatePassword(SQLModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _validate_new_password(cls, value: str) -> str:
        return validate_password_strength(value)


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
    admission: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSON, nullable=True)
    )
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
    # The colour sequence of the flash step (D-045), e.g. ["blue", "red", "white", "green", "red"]
    flash: list[str] = Field(sa_column=Column(JSON, nullable=False))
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


class FlashPlanPublic(SQLModel):
    """The flash step (D-045): the browser shows "hold still" for `lead_ms`, then each colour
    for `segment_ms`, fading in over `fade_ms`, and reports when each one was on screen. The
    photosensitivity warning is on the step before recording starts."""

    colours: list[str]
    segment_ms: int
    fade_ms: int
    lead_ms: int


class LivenessSessionPublic(SQLModel):
    nonce: uuid.UUID
    challenge: list[ChallengeStepPublic]
    flash: FlashPlanPublic
    cap_ms: int


class CapturePublic(SQLModel):
    capture_id: str
    kind: CaptureKind


class CardCapturePublic(CapturePublic):
    admission: CardAdmission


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


class PasswordRecoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Syntax only: an existing account must be able to recover whatever its domain.
    email: EmailStr = Field(max_length=255)


class NewPassword(SQLModel):
    token: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("token", mode="before")
    @classmethod
    def _strip_token(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("new_password")
    @classmethod
    def _validate_new_password(cls, value: str) -> str:
        return validate_password_strength(value)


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
    """One field #2 read from the card, encrypted (`ekyc.storage.fields.FieldCipher`, bound to
    the row, the field and the column). `capture_id` is the card front the read belongs to:
    the back's fields (expiry, issue date) sit under it too, so one OCR run is one field set. The applicant's correction (D-034) sits next to the OCR value,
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


# ---- Alerts (#12, policy T1) ---------------------------------------------------------------
# One replay run (`run_id`) is one pass of the AML replay; a reset starts a new run, so the
# same transactions replayed again never collide with the alerts of an earlier run.


class AlertRow(SQLModel, table=True):
    """One T1 alert of one replay run: every field of the `Alert` contract (`to_alert()` gives
    it back exactly) and its explanation. The window times are the file's naive timestamps."""

    __tablename__ = "alert"
    __table_args__ = (
        UniqueConstraint("run_id", "alert_id"),
        UniqueConstraint("run_id", "account_id", "window_start"),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    run_id: str = Field(max_length=64)
    alert_id: str = Field(max_length=64)
    account_id: str = Field(max_length=64)
    counterparty_account_ids: list[str] = Field(
        sa_column=Column(ARRAY(String), nullable=False)
    )
    # the file's naive timestamps (D-040), stored as they are
    window_start: datetime = Field(sa_column=Column(DateTime(), nullable=False))
    window_end: datetime = Field(sa_column=Column(DateTime(), nullable=False))
    opened_at: datetime = Field(sa_column=Column(DateTime(), nullable=False))
    transaction_ids: list[str] = Field(sa_column=Column(ARRAY(String), nullable=False))
    score: float | None = None
    threshold: float | None = None
    velocity_rule_hits: list[str] = Field(
        sa_column=Column(ARRAY(String), nullable=False)
    )
    explanation_ref: str | None = Field(default=None, max_length=128)
    explanation: dict[str, Any] | None = Field(default=None, sa_column=Column(JSONB))
    transactions: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    )
    case_id: str | None = Field(default=None, max_length=64)
    flag: str | None = Field(default=None, max_length=16)
    error_reasons: list[str] = Field(sa_column=Column(ARRAY(String), nullable=False))
    model_version: str | None = Field(default=None, max_length=64)
    model_sha256: str | None = Field(default=None, max_length=64)
    trace_id: str | None = Field(default=None, max_length=32)
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )

    def to_alert(self) -> Alert:
        return Alert.model_validate(
            self.model_dump(
                exclude={
                    "id",
                    "run_id",
                    "explanation",
                    "transactions",
                    "created_at",
                    "model_version",
                    "model_sha256",
                    "trace_id",
                },
                mode="python",
            )
        )

    def to_explanation(self) -> AlertExplanation | None:
        if self.explanation is None:
            return None
        return AlertExplanation.model_validate(self.explanation)


class BusinessClock(SQLModel, table=True):
    """One AML replay run: which data day it has played, and the whole-day offset from the
    file's dates to the business dates the screens show (`ekyc.risk.replay.clock`). One run
    is current; a reset starts a new one."""

    __tablename__ = "business_clock"
    __table_args__ = (
        Index(
            "ix_business_clock_one_current",
            "is_current",
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )

    run_id: str = Field(primary_key=True, max_length=64)
    offset_days: int
    last_day: date | None = None  # the last data day played; None before the first
    is_current: bool
    started_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )
    advanced_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))


# ---- Onboarding sessions, HITL cases, decisions and notes --------------------------------


class OnboardingSession(SQLModel, table=True):
    """Per-applicant onboarding session state and capture pointers."""

    __tablename__ = "onboarding_session"
    __table_args__ = (
        Index(
            "ix_onboarding_session_id_hash_submitted_at",
            "id_number_hash",
            "submitted_at",
        ),
    )

    case_id: str = Field(primary_key=True, max_length=64)
    owner_id: uuid.UUID = Field(
        foreign_key="user.id", nullable=False, ondelete="CASCADE", index=True
    )
    status: str = Field(default="in_progress", max_length=24)
    retake_hint: str | None = Field(default=None, max_length=16)
    card_retakes: int = 0
    review_requested: bool = False
    id_number_hash: str | None = Field(default=None, max_length=64)
    submitted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    front_capture_id: str | None = Field(
        default=None, foreign_key="capture.id", max_length=32, ondelete="SET NULL"
    )
    back_capture_id: str | None = Field(
        default=None, foreign_key="capture.id", max_length=32, ondelete="SET NULL"
    )
    liveness_capture_id: str | None = Field(
        default=None, foreign_key="capture.id", max_length=32, ondelete="SET NULL"
    )
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )
    updated_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )


class ReviewCase(SQLModel, table=True):
    """One HITL review item (`onboarding` or `transaction_alert`) matching `Case`."""

    __tablename__ = "review_case"
    __table_args__ = (
        ForeignKeyConstraint(
            ["run_id", "alert_id"],
            ["alert.run_id", "alert.alert_id"],
            name="fk_review_case_alert",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "(kind = 'onboarding' AND applicant_id IS NOT NULL AND run_id IS NULL AND alert_id IS NULL) "
            "OR (kind = 'transaction_alert' AND applicant_id IS NULL AND run_id IS NOT NULL AND alert_id IS NOT NULL)",
            name="ck_review_case_kind_target",
        ),
        Index(
            "ix_review_case_one_per_alert",
            "run_id",
            "alert_id",
            unique=True,
            postgresql_where=text("alert_id IS NOT NULL"),
        ),
    )

    case_id: str = Field(primary_key=True, max_length=64)
    kind: str = Field(max_length=24, index=True)
    status: str = Field(max_length=16, index=True)
    opened_at: datetime = Field(sa_type=DateTime(timezone=True))
    applicant_id: str | None = Field(default=None, max_length=64, index=True)
    run_id: str | None = Field(default=None, max_length=64)
    alert_id: str | None = Field(default=None, max_length=64)
    assigned_to: str | None = Field(default=None, max_length=64, index=True)
    decision_id: str | None = Field(default=None, max_length=64)
    onboarding_summary: str | None = Field(default=None, max_length=4096)
    updated_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )

    def to_case(self) -> Case:
        return Case.model_validate(
            {
                "case_id": self.case_id,
                "kind": self.kind,
                "status": self.status,
                "opened_at": self.opened_at,
                "applicant_id": self.applicant_id,
                "alert_id": self.alert_id,
                "assigned_to": self.assigned_to,
                "decision_id": self.decision_id,
            }
        )


class DecisionRow(SQLModel, table=True):
    """Append-only record of every policy or reviewer `Decision`."""

    __tablename__ = "decision"

    decision_id: str = Field(primary_key=True, max_length=64)
    case_id: str = Field(max_length=64, index=True)
    outcome: str = Field(max_length=8)
    decided_by: str = Field(max_length=16)
    rule_trace: list[dict[str, Any]] = Field(sa_column=Column(JSONB, nullable=False))
    flags: list[str] = Field(sa_column=Column(ARRAY(String), nullable=False))
    policy_version: str = Field(max_length=64)
    reviewer_id: str | None = Field(default=None, max_length=64)
    reason_code: str | None = Field(default=None, max_length=64)
    action: str | None = Field(default=None, max_length=32)
    trace_id: str | None = Field(default=None, max_length=32, index=True)
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )

    def to_decision(self) -> Decision:
        return Decision.model_validate(
            self.model_dump(
                exclude={"decision_id", "trace_id", "created_at"}, mode="python"
            )
        )


class InvestigationNoteRow(SQLModel, table=True):
    """Append-only investigation evidence with an optional AI summary."""

    __tablename__ = "investigation_note"
    __table_args__ = (
        ForeignKeyConstraint(
            ["run_id", "alert_id"],
            ["alert.run_id", "alert.alert_id"],
            name="fk_investigation_note_alert",
            ondelete="CASCADE",
        ),
        Index("ix_investigation_note_alert", "run_id", "alert_id"),
    )

    note_id: str = Field(primary_key=True, max_length=64)
    run_id: str = Field(max_length=64)
    alert_id: str = Field(max_length=64)
    facts: dict[str, Any] = Field(sa_column=Column(JSONB, nullable=False))
    reasons: list[dict[str, Any]] = Field(sa_column=Column(JSONB, nullable=False))
    summary: str | None = Field(max_length=300)
    tool_call_ids: list[str] = Field(sa_column=Column(ARRAY(String), nullable=False))
    prompt_version: str | None = Field(max_length=64)
    provenance_checked: bool
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )

    def to_note(self) -> InvestigationNote:
        return InvestigationNote.model_validate(
            self.model_dump(exclude={"run_id", "created_at"}, mode="python")
        )


# ---- Tamper-evident hash-chained audit log ------------------------------------------------


class AuditPayloadRow(SQLModel, table=True):
    """Detached JSONB payloads referenced by `audit_event.payload_ref` (PDPA-erasable)."""

    __tablename__ = "audit_payload"

    payload_ref: str = Field(primary_key=True, max_length=64)
    payload: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONB, nullable=True)
    )
    erased_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )


class AuditEventRow(SQLModel, table=True):
    """One hash-chained link in the append-only audit log (gapless `seq`, no SERIAL)."""

    __tablename__ = "audit_event"

    seq: int = Field(
        sa_column=Column(BigInteger, primary_key=True, autoincrement=False)
    )
    at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    actor: str = Field(max_length=64)
    type: str = Field(max_length=64)
    payload_ref: str = Field(
        foreign_key="audit_payload.payload_ref", max_length=64, unique=True
    )
    payload_hash: str = Field(max_length=64)
    trace_id: str | None = Field(default=None, max_length=32, index=True)
    prev_hash: str = Field(max_length=64)
    hash: str = Field(max_length=64)

    def to_audit_event(self) -> AuditEvent:
        return AuditEvent.model_validate(self.model_dump(mode="python"))


# ---- Daily PSI drift reports -----------------------------------


class DriftReportRow(SQLModel, table=True):
    """One replayed day's PSI against the train days, per input and for #12's score
    (`ekyc.service.monitoring.drift_baseline`). `score_psi` is null when #12 did not score."""

    __tablename__ = "drift_report"
    __table_args__ = (UniqueConstraint("run_id", "window_start"),)

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    run_id: str = Field(max_length=64)
    window_start: datetime = Field(sa_column=Column(DateTime(), nullable=False))
    window_end: datetime = Field(sa_column=Column(DateTime(), nullable=False))
    txn_count: int
    alert_count: int
    alert_rate: float
    score_psi: float | None = None
    feature_psi: dict[str, float] = Field(sa_column=Column(JSONB, nullable=False))
    flagged: bool
    created_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )


# ---- Bank accounts and their transactions (the demo bank) --------------------------------


class BankAccount(SQLModel, table=True):
    """One account of the bank: an IBM AML HI-Small account (`<bank>/<account>`, the id the
    replay and the alerts use), held by one customer. A spare account (no owner, a
    `hold_order`) waits for someone who passes onboarding live: each approval takes the lowest
    free one and clears its `hold_order`. With no spare left, the approval opens a provisional
    `ONB/...` account, which the next bank load binds to a dataset account (`app.bank`,
    `app.demo_bank`)."""

    __tablename__ = "bank_account"

    account_id: str = Field(primary_key=True, max_length=64)
    owner_id: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", ondelete="SET NULL", unique=True
    )
    hold_order: int | None = Field(default=None, unique=True)
    opened_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))


class BankTransaction(SQLModel, table=True):
    """One row of `HI-Small_Trans.csv`, as the `Transaction` contract reads it: `txn_id` is
    the row index, money is exact, the timestamp is the file's naive one. The laundering label
    is not stored: nothing in the app may see it."""

    __tablename__ = "bank_transaction"
    __table_args__ = (
        Index("ix_bank_transaction_from_at", "from_account", "at"),
        Index("ix_bank_transaction_to_at", "to_account", "at"),
    )

    txn_id: int = Field(sa_column=Column(BigInteger, primary_key=True))
    at: datetime = Field(sa_column=Column(DateTime(), nullable=False, index=True))
    from_account: str = Field(max_length=64)
    to_account: str = Field(max_length=64)
    amount_paid: Decimal = Field(sa_column=Column(Numeric(24, 6), nullable=False))
    payment_currency: str = Field(max_length=32)
    amount_received: Decimal = Field(sa_column=Column(Numeric(24, 6), nullable=False))
    receiving_currency: str = Field(max_length=32)
    payment_format: str = Field(max_length=32)


class BankIngestRun(SQLModel, table=True):
    """Progress and normalization summary for one `demo_bank` ingest job."""

    __tablename__ = "bank_ingest_run"

    run_id: str = Field(primary_key=True, max_length=64)
    status: str = Field(max_length=16)  # queued | running | done | failed
    stage: str = Field(
        max_length=32
    )  # queued | reading_csv | binding_accounts | normalizing | loading_transactions | indexing | done | failed
    source_name: str = Field(max_length=128)
    raw_rows: int = 0
    ingested_rows: int = 0
    tail_dropped: int = 0
    total_accounts: int = 0
    onboarded_bound: int = 0
    background_accounts: int = 0
    spare_slots: int = 0
    currencies: int = 0
    fx_version: str = Field(default="fx_v1", max_length=32)
    fx_base: str = Field(default="USD", max_length=16)
    day_stats: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    )
    duration_ms: int | None = None
    error: str | None = Field(default=None, max_length=1024)
    started_at: datetime = Field(
        default_factory=get_datetime_utc, sa_type=DateTime(timezone=True)
    )
    finished_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))


class ChatConversation(SQLModel, table=True):
    """A reviewer's assistant conversation: its title, the safe context from its last accepted
    turns for the model (D-055), and its turn count. Its turns are `chat_turn` rows."""

    __tablename__ = "chat_conversation"
    __table_args__ = (
        Index("ix_chat_conversation_owner_updated", "owner_id", "updated_at"),
    )

    owner_id: uuid.UUID = Field(
        primary_key=True, foreign_key="user.id", ondelete="CASCADE"
    )
    session_id: str = Field(primary_key=True, max_length=64)
    context: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSONB, nullable=False)
    )
    # answered turns so far: a turn saves only if no other turn saved since it read the context
    turns: int = Field(default=0, sa_column_kwargs={"server_default": text("0")})
    # set from the first storable question (LLM or cut short), or renamed by the reviewer
    title: str | None = Field(default=None, max_length=120)
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        sa_column_kwargs={"server_default": text("now()")},
    )
    updated_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        sa_column_kwargs={"server_default": text("now()")},
    )


# ---- Assistant turns (`app.chatbot.turns`) --------------------------------------------------


class ChatTurn(SQLModel, table=True):
    """One assistant turn and its feedback, and what the UI needs to redraw it (D-055): the
    question and answer as redacted text, the blocks, citations, follow-ups and scope.
    `trace_id` identifies the turn's trace and `pii_redacted` marks redaction."""

    __tablename__ = "chat_turn"
    __table_args__ = (
        CheckConstraint("role = 'reviewer'", name="ck_chat_turn_role"),
        CheckConstraint(
            "response_status IN ('ok', 'empty', 'refused', 'error')",
            name="ck_chat_turn_response_status",
        ),
        CheckConstraint(
            "stop_reason IN ('blocked', 'declined', 'answered', 'step_cap', 'fallback')",
            name="ck_chat_turn_stop_reason",
        ),
        CheckConstraint(
            "feedback_rating IN ('up', 'down')",
            name="ck_chat_turn_feedback_rating",
        ),
    )

    message_id: str = Field(primary_key=True, max_length=64)
    session_id: str = Field(max_length=64, index=True)
    reviewer_id: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", ondelete="SET NULL", index=True
    )
    role: str = Field(
        default="reviewer",
        max_length=16,
        sa_column_kwargs={"server_default": text("'reviewer'")},
    )
    guardrail_allowed: bool
    guardrail_category: str = Field(max_length=64, index=True)
    response_status: str = Field(max_length=16)
    stop_reason: str = Field(max_length=16)
    tools_called: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    )
    output_guardrail_passed: bool = Field(
        default=True, sa_column_kwargs={"server_default": text("true")}
    )
    output_guardrail_issues: list[Any] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    )
    question: str = Field(sa_column=Column(Text, nullable=False))
    answer_markdown: str = Field(sa_column=Column(Text, nullable=False))
    blocks: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    )
    citations: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    )
    followups: list[dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    )
    scope: dict[str, Any] | None = Field(default=None, sa_column=Column(JSONB))
    latency_ms: int
    trace_id: str = Field(max_length=32)
    pii_redacted: bool = Field(
        default=False, sa_column_kwargs={"server_default": text("false")}
    )
    feedback_rating: str | None = Field(default=None, max_length=8)
    feedback_comment: str | None = Field(default=None, sa_column=Column(Text))
    feedback_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),
        sa_column_kwargs={"server_default": text("now()")},
        index=True,
    )


# ---- Traced runs and spans (Langfuse-style local traces) ---------------------------------


class Trace(SQLModel, table=True):
    """One traced onboarding run or replay day, with rolled-up latency, tokens and cost."""

    __tablename__ = "trace"

    trace_id: str = Field(primary_key=True, max_length=32)
    name: str = Field(max_length=64, index=True)
    subject_id: str | None = Field(default=None, max_length=64, index=True)
    user_id: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", ondelete="SET NULL", index=True
    )
    started_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False, index=True)
    )
    duration_ms: float
    llm_ms: float = 0.0
    tool_ms: float = 0.0
    outcome: str | None = Field(default=None, max_length=32)
    spans: int
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0  # priced calls only; see `unpriced`
    unpriced: int = 0  # LLM calls that spent tokens on a model with no price


class TraceSpan(SQLModel, table=True):
    """One nested `observe()` span inside a `Trace`."""

    __tablename__ = "trace_span"

    id: str = Field(primary_key=True, max_length=16)
    trace_id: str = Field(
        foreign_key="trace.trace_id", max_length=32, ondelete="CASCADE", index=True
    )
    parent_id: str | None = Field(default=None, max_length=16)
    name: str = Field(max_length=64)
    kind: str = Field(max_length=16)
    start_ms: float
    duration_ms: float
    status: str = Field(max_length=16)
    model: str | None = Field(default=None, max_length=64)
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float | None = None
    attrs: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSONB, nullable=False)
    )


class LlmSpend(SQLModel, table=True):
    """What the LLM provider was paid on one UTC day, summed over every process. It caps
    the spend (`LLM_DAILY_BUDGET_USD`) and survives the pipeline reset."""

    __tablename__ = "llm_spend"

    day: date = Field(primary_key=True)
    usd: float = 0.0
    calls: int = 0
