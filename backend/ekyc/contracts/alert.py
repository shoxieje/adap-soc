"""Alert and InvestigationNote: the transaction leg. FIRST DRAFT until C0.

An alert opens a HITL case. Nothing locks an account automatically (policy T1, D-008).
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Alert(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    alert_id: str
    # One alert per sending account per scoring window. The scoring unit is the transaction
    # (the labels are per transaction); the false-alarm rate is counted over transactions.
    account_id: str
    # the receiving accounts of the flagged transactions: in a fan-in the suspect is the
    # receiving (mule) account, so it must be on the alert too
    counterparty_account_ids: list[str] = Field(default_factory=list)
    window_start: datetime
    window_end: datetime
    opened_at: datetime
    transaction_ids: list[str] = Field(min_length=1)  # the transactions T1 flagged
    # highest #12 AML score among them; None when #12 errored (T1 CHECK_ERROR). Amounts are
    # never stored here: they come from finance tools.
    score: float | None
    threshold: float | None
    velocity_rule_hits: list[str] = Field(
        default_factory=list
    )  # evidence, not a trigger
    # SHAP values / graph evidence, stored by reference
    explanation_ref: str | None = None
    case_id: str | None = None

    @model_validator(mode="after")
    def _window_is_ordered(self) -> Alert:
        if self.window_end < self.window_start:
            raise ValueError("window_end is before window_start")
        return self


class InvestigationNote(BaseModel):
    """Written by the investigator agent. AI-written and non-binding; a reviewer decides."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    note_id: str
    alert_id: str
    text: str
    tool_call_ids: list[str]  # every number in `text` must come from one of these calls
    prompt_version: str
    provenance_checked: bool
