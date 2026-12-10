"""Schema of ekyc/policy/thresholds.yaml.

The file is loaded by `ekyc.policy.thresholds.load_thresholds()`. Checks receive their own
`CheckThreshold` from the caller; they do not read the file.
"""

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ekyc.contracts.check import Direction
from ekyc.contracts.liveness import FLASH_RGB


class CheckThreshold(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    direction: Direction
    threshold: float | None  # None = not tuned yet
    grey_zone: tuple[float, float] | None = None
    # e.g. forgery score >= hard threshold -> hard_fail
    hard_threshold: float | None = None


class RetryBudgets(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    quality_per_step: int = Field(ge=0)
    face_liveness_retakes: int = Field(ge=0)
    attempts_per_id_number_24h: int = Field(ge=0)


class FlashSettings(BaseModel):
    """The colour flash at the end of the clip (D-045)."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    colours: list[str] = Field(min_length=2)  # names in contracts.liveness.FLASH_RGB
    segments: int = Field(ge=3)  # drawn from `colours`, no colour twice in a row
    segment_ms: int = Field(ge=500)  # at most 2 changes a second (WCAG 2.3.1 allows 3)
    fade_ms: int = Field(ge=0)  # cross-fade at the start of each segment
    lead_ms: int = Field(ge=0)  # "hold still" on the live view before the first colour

    @model_validator(mode="after")
    def _known_colours(self) -> FlashSettings:
        unknown = set(self.colours) - FLASH_RGB.keys()
        if unknown or len(set(self.colours)) != len(self.colours):
            raise ValueError(
                f"flash colours must be distinct names of FLASH_RGB: {unknown}"
            )
        return self


class LivenessClip(BaseModel):
    """The liveness challenge and the bounds of the recorded clip (D-035)."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    challenge_pool: list[str] = Field(min_length=2)  # M1's call (A-010)
    challenge_actions: int = Field(ge=1)  # drawn from the pool, then "straight"
    gap_ms: tuple[int, int]  # random pause range between two actions
    cap_s: float = Field(gt=0)  # a longer clip is rejected before any check runs
    min_s: float = Field(gt=0)
    decode_fps: int = Field(gt=0)
    min_short_side: int = Field(gt=0)  # pixels
    upload_grace_s: float = Field(ge=0)  # after the cap, for a slow uplink
    # per applicant: otherwise one could redraw the challenge until it fits a recorded clip
    max_sessions_24h: int = Field(ge=1)
    flash: FlashSettings


class Thresholds(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    # onboarding checks that must all be present and pass for GREEN (R5)
    required_checks: list[str]
    # live checks only: onboarding #1-#10 and the AML detector #12 (T1 reads `aml`).
    # The offline fraud detector #11 keeps its operating point in the L1 run config.
    checks: dict[str, CheckThreshold]
    retry_budgets: RetryBudgets
    liveness_clip: LivenessClip

    @model_validator(mode="after")
    def _aml_has_one_cut(self) -> Thresholds:
        """T1 alerts on one cut (architecture §6): a grey zone or hard threshold on `aml` would
        give it statuses T1 does not define."""
        aml = self.checks.get("aml")
        if aml is not None and (aml.grey_zone or aml.hard_threshold is not None):
            raise ValueError(
                "aml takes a threshold only: no grey_zone, no hard_threshold"
            )
        return self
