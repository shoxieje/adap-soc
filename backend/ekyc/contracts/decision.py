"""Decision and RuleHit.

Only `ekyc.policy` and a reviewer (through `ekyc.hitl`) write a Decision. The import-boundary
contracts in backend/pyproject.toml keep this module out of `ekyc.agent`, `ekyc.checks` and
`ekyc.risk`.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Outcome = Literal["GREEN", "AMBER", "RED"]
ReviewerAction = Literal["approve", "reject", "request_documents"]
ACTION_OUTCOME: dict[ReviewerAction, Outcome] = {
    "approve": "GREEN",
    "reject": "RED",
    "request_documents": "AMBER",
}
RuleInput = float | int | str | bool | None

# Why a case is AMBER or RED, for the reviewer (never shown to the applicant: anti-probing).
# Set by policy from the check that fired the rule; the effect (RED = evidence of fraud,
# AMBER = uncertain) is on the RuleHit.
Flag = Literal[
    "BLACKLISTED",  # #8
    "DUPLICATE_IDENTITY",  # #9: same face, another ID
    "FORGED_DOCUMENT",  # #4: forgery / recapture
    "ID_RULE_VIOLATION",  # #3
    "FACE_MISMATCH",  # #5
    "SPOOF_SUSPECTED",  # #6: liveness
    "DEEPFAKE_SUSPECTED",  # #7: report-only, never RED alone
    "SUSPICIOUS_ATTEMPTS",  # #10
    "RETRY_EXHAUSTED",  # #1: quality retakes used up
    "OCR_UNCERTAIN",  # #2
    "CHECK_ERROR",  # a check could not produce a result
    "CHECK_MISSING",  # a required check never ran
]


class RuleHit(BaseModel):
    """One line of the rule trace, e.g. RuleHit(rule="R3", inputs={"face_match": 0.41}, effect="AMBER")."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rule: str
    inputs: dict[str, RuleInput]
    effect: Literal["GREEN", "AMBER", "RED", "request_retake", "alert"]
    flag: Flag | None = None  # None for R5 (GREEN), R1b and a T1 score hit


class Decision(BaseModel):
    """Produced ONLY by policy/ or a reviewer."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    outcome: Outcome
    decided_by: Literal["policy", "reviewer"]
    rule_trace: list[RuleHit]
    # one per reason, RED reasons first; empty when policy outcome is GREEN
    flags: list[Flag] = Field(default_factory=list)
    policy_version: str
    # Reviewer decisions (`decided_by == "reviewer"`) carry who decided, why, and the HITL action.
    reviewer_id: str | None = None
    reason_code: str | None = None
    action: ReviewerAction | None = None

    @model_validator(mode="after")
    def _validate_decision_invariants(self) -> Decision:
        if self.decided_by == "policy":
            if (self.outcome == "GREEN") != (self.flags == []):
                raise ValueError(
                    "a policy decision has flags exactly when it is not GREEN"
                )
            if (
                self.reviewer_id is not None
                or self.reason_code is not None
                or self.action is not None
            ):
                raise ValueError(
                    "policy decisions cannot carry reviewer_id, reason_code, or action"
                )
        else:
            if self.reviewer_id is None or not self.reviewer_id.strip():
                raise ValueError("reviewer decisions require a non-empty reviewer_id")
            if self.reason_code is None or not self.reason_code.strip():
                raise ValueError("reviewer decisions require a non-empty reason_code")
            if self.action is None:
                raise ValueError("reviewer decisions require an action")
            expected = ACTION_OUTCOME[self.action]
            if self.outcome != expected:
                raise ValueError(
                    f"action {self.action!r} maps to outcome {expected!r}, got {self.outcome!r}"
                )
        return self
