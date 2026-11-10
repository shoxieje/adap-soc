"""Decision and RuleHit. DRAFT until C0.

Only `ekyc.policy` and a reviewer (through `ekyc.hitl`) write a Decision. The import-boundary
contracts in backend/pyproject.toml keep this module out of `ekyc.agent`, `ekyc.checks` and
`ekyc.risk`.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

Outcome = Literal["GREEN", "AMBER", "RED"]
RuleInput = float | int | str | bool | None


class RuleHit(BaseModel):
    """One line of the rule trace, e.g. RuleHit(rule="R3", inputs={"face_match": 0.41}, effect="AMBER")."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rule: str
    inputs: dict[str, RuleInput]
    effect: Literal["GREEN", "AMBER", "RED", "request_retake", "alert"]


class Decision(BaseModel):
    """Produced ONLY by policy/ or a reviewer."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    outcome: Outcome
    decided_by: Literal["policy", "reviewer"]
    rule_trace: list[RuleHit]
    policy_version: str
    # Open for C0: reviewer decisions need a reviewer id and a reason code (PRD §5 B.9),
    # and "approve / reject / request more documents" does not map 1:1 onto GREEN/AMBER/RED.
