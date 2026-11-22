"""AuditEvent: one link of the hash-chained audit log."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AuditEvent(BaseModel):
    """hash = H(prev_hash + canonical event body). The hashing rule is frozen with this model."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    seq: int = Field(ge=0)
    at: datetime
    actor: str  # e.g. "policy", "agent:planner", "reviewer:<user id>"
    type: str  # e.g. "check.completed", "policy.decided", "reviewer.decided"
    # reference to the stored payload, never raw images or full ID numbers
    payload_ref: str
    payload_hash: str
    trace_id: str | None = None
    prev_hash: str
    hash: str
