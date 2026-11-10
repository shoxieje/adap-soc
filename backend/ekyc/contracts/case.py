"""Case: one HITL item, onboarding or transaction alert. FIRST DRAFT until C0."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

CaseStatus = Literal["open", "in_review", "decided"]


class Case(BaseModel):
    """Lifecycle: open -> in_review -> decided (architecture §5)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    kind: Literal["onboarding", "transaction_alert"]
    status: CaseStatus
    opened_at: datetime
    applicant_id: str | None = None  # onboarding cases
    alert_id: str | None = None  # transaction-alert cases
    assigned_to: str | None = None  # reviewer user id
    decision_id: str | None = None  # set when status == "decided"
