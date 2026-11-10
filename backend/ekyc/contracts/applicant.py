"""ApplicantProfile: case memory across sessions (data.md §3). FIRST DRAFT until C0."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SessionSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    session_id: str
    started_at: datetime
    ended_at: datetime | None = None


class Attempt(BaseModel):
    """One upload or check attempt. Input to the attempt-pattern check #10."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    at: datetime
    step: str  # e.g. "doc_upload", "selfie_upload"
    device_id: str | None = None
    id_number_hash: str | None = None


class ApplicantProfile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    applicant_id: str
    user_id: str
    id_number_hash: str | None = None  # never the full ID number
    # row id in pgvector; the vector stays in the database
    face_embedding_ref: str | None = None
    sessions: list[SessionSummary] = Field(default_factory=list)
    attempts: list[Attempt] = Field(default_factory=list)
    # Ids of past Decisions. Not the Decision objects: the agent reads profiles, and
    # ekyc.contracts.decision must stay out of its import graph.
    decision_ids: list[str] = Field(default_factory=list)
