"""Human-review service flow: records a reviewer Decision and closes a review case."""

from ekyc.audit.log import AuditLog
from ekyc.contracts.case import Case
from ekyc.contracts.decision import (
    ACTION_OUTCOME,
    Decision,
    Flag,
    ReviewerAction,
    RuleHit,
)
from ekyc.hitl.store import (
    CaseAlreadyDecidedError,
    CaseNotFoundError,
    CaseStore,
    DecisionStore,
)
from ekyc.observe import observe
from ekyc.policy.engine import POLICY_CODE_VERSION


def record_reviewer_decision(
    *,
    case_id: str,
    reviewer_id: str,
    action: ReviewerAction,
    reason_code: str,
    cases: CaseStore,
    decisions: DecisionStore,
    audit: AuditLog,
    flags: list[Flag] | None = None,
    rule_trace: list[RuleHit] | None = None,
    policy_version: str = POLICY_CODE_VERSION,
) -> tuple[Case, Decision, str]:
    """Validate case state, record the append-only reviewer `Decision`, close `case_id` and
    append the audit event, all in the caller's transaction (S-11: every decision is audited)."""
    with observe(
        "review.decided", case_id=case_id, action=action, reason_code=reason_code
    ) as o:
        case = cases.get(case_id)
        if case is None:
            raise CaseNotFoundError(case_id)
        if case.status == "decided":
            raise CaseAlreadyDecidedError(case_id)
        decision = Decision(
            case_id=case_id,
            outcome=ACTION_OUTCOME[action],
            decided_by="reviewer",
            rule_trace=list(rule_trace or []),
            flags=list(flags or []),
            policy_version=policy_version,
            reviewer_id=reviewer_id,
            reason_code=reason_code,
            action=action,
        )
        decision_id = decisions.record(decision, trace_id=o.trace_id)
        updated = cases.mark_decided(case_id, decision_id)
        audit.append(
            actor=f"reviewer:{reviewer_id}",
            event_type="reviewer.decided",
            payload={
                "case_id": case_id,
                "decision_id": decision_id,
                "action": action,
                "outcome": decision.outcome,
                "reason_code": reason_code,
            },
            trace_id=o.trace_id,
        )
        o.note(outcome=decision.outcome, decision_id=decision_id)
        return updated, decision, decision_id
