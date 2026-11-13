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


class Thresholds(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # onboarding checks that must all be present and pass for GREEN (R5)
    required_checks: list[str]
    # live checks only: onboarding #1-#10 and the AML detector #12 (T1 reads `aml`).
    # The offline fraud detector #11 keeps its operating point in the L1 run config.
    checks: dict[str, CheckThreshold]
    retry_budgets: RetryBudgets
