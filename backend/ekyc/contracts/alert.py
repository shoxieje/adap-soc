"""Alert and InvestigationNote: the transaction leg. FIRST DRAFT until C0.

An alert opens a HITL case. Nothing locks an account automatically (policy T1, D-008).
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Alert(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    alert_id: str
    account_id: str
    opened_at: datetime
    sources: list[Literal["txn_model", "velocity_rule", "graph"]]
    # #11 score. Amounts are never stored here: they come from finance tools.
    score: float | None
    threshold: float | None
    velocity_rule_hits: list[str] = Field(default_factory=list)
    # SHAP values / graph evidence, stored by reference
    explanation_ref: str | None = None
    case_id: str | None = None


class InvestigationNote(BaseModel):
    """Written by the investigator agent. AI-written and non-binding; a reviewer decides."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    note_id: str
    alert_id: str
    text: str
    tool_call_ids: list[str]  # every number in `text` must come from one of these calls
    prompt_version: str
    provenance_checked: bool
