"""Schema of ekyc/policy/thresholds.yaml. DRAFT until C0.

The file is loaded by `ekyc.policy.thresholds.load_thresholds()`. Checks receive their own
`CheckThreshold` from the caller; they do not read the file.
"""

from pydantic import BaseModel, ConfigDict, Field

from ekyc.contracts.check import Direction


class CheckThreshold(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    direction: Direction
    threshold: float | None  # None = not tuned yet
    grey_zone: tuple[float, float] | None = None
    # e.g. forgery score >= hard threshold -> hard_fail
    hard_threshold: float | None = None


class RetryBudgets(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    quality_per_step: int = Field(ge=0)
    face_liveness_retakes: int = Field(ge=0)
    attempts_per_id_number_24h: int = Field(ge=0)


class TransactionThresholds(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # #11 score at the chosen operating point; None = not chosen yet
    alert_score: float | None


class Thresholds(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # onboarding checks that must all be present and pass for GREEN (R5)
    required_checks: list[str]
    checks: dict[str, CheckThreshold]
    retry_budgets: RetryBudgets
    transactions: TransactionThresholds
