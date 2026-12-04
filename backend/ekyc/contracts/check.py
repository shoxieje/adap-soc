"""CheckResult: the output of every deterministic check #1-#14."""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

CheckStatus = Literal["pass", "grey", "fail", "hard_fail", "error"]
Direction = Literal["higher_is_safer", "higher_is_riskier"]


class CheckInput(BaseModel):
    """What a check receives. Each check's owner adds its own input schema here."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    subject_id: str  # case_id for onboarding checks, account id for transaction checks
    # The day the evidence is from (onboarding: the card capture). A date rule compares to
    # this, never to the clock, so a rerun or a replay gives the same result.
    as_of: date
    # References only, never raw images. Onboarding: "card_front", "card_back" and
    # "liveness_capture" hold capture ids (load them with ekyc.storage.captures); a
    # transaction check gets its window id.
    refs: dict[str, str] = Field(default_factory=dict)
    # Typed field data, e.g. OCR fields. Passed as data, never concatenated into a prompt.
    fields: dict[str, str] = Field(default_factory=dict)


class CheckResult(BaseModel):
    """Architecture §5. Every number the LLM may quote comes from one of these."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    check: str  # e.g. "face_match"
    score: float | None  # raw score from the model or rule
    direction: Direction
    threshold: float | None
    # confidence-warning band, from thresholds.yaml
    grey_zone: tuple[float, float] | None
    status: CheckStatus
    reasons: list[str]  # machine codes, e.g. "FACE_SCORE_BELOW_THRESHOLD"
    # references (image ids, matched blacklist row), never raw images
    evidence: dict[str, Any]
    model_version: str
    latency_ms: int = Field(ge=0)
    # where the time went, e.g. {"load": 4, "detect": 31, "infer": 212}; see ekyc.timing
    timings_ms: dict[str, int] = Field(default_factory=dict)
