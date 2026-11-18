import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import EmailStr, model_validator
from sqlalchemy import JSON, Column, DateTime
from sqlmodel import Field, Relationship, SQLModel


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
    items: list[Item] = Relationship(back_populates="owner", cascade_delete=True)


# Properties to return via API, id is always required
class UserPublic(UserBase):
    id: uuid.UUID
    created_at: datetime | None = None


class UsersPublic(SQLModel):
    data: list[UserPublic]
    count: int


# Shared properties
class ItemBase(SQLModel):
    title: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=255)


# Properties to receive on item creation
class ItemCreate(ItemBase):
    pass


# Properties to receive on item update
class ItemUpdate(SQLModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=255)


# Database model, database table inferred from class name
class Item(ItemBase, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    created_at: datetime | None = Field(default_factory=get_datetime_utc)
    owner_id: uuid.UUID = Field(
        foreign_key="user.id", nullable=False, ondelete="CASCADE"
    )
    owner: User | None = Relationship(back_populates="items")


# Properties to return via API, id is always required
class ItemPublic(ItemBase):
    id: uuid.UUID
    owner_id: uuid.UUID
    created_at: datetime | None = None


class ItemsPublic(SQLModel):
    data: list[ItemPublic]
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
