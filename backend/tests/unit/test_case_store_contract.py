"""C0 Decision invariants, HITL store contracts, and `record_reviewer_decision`."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from ekyc.audit.log import InMemoryAuditLog
from ekyc.contracts.alert import (
    InvestigationAmount,
    InvestigationFacts,
    InvestigationNote,
)
from ekyc.contracts.decision import ACTION_OUTCOME, Decision, ReviewerAction
from ekyc.hitl.store import (
    CaseAlreadyDecidedError,
    CaseNotFoundError,
    CaseStore,
    DecisionStore,
    InMemoryCaseStore,
    InMemoryDecisionStore,
    InMemoryInvestigationNoteStore,
    InvestigationNoteStore,
)
from ekyc.service.review import record_reviewer_decision

T0 = datetime(2026, 11, 22, 9, 0, tzinfo=UTC)
T1 = datetime(2026, 11, 22, 9, 5, tzinfo=UTC)


@dataclass
class HitlStoresUnderTest:
    cases: CaseStore
    decisions: DecisionStore
    notes: InvestigationNoteStore
    seed_alert: Callable[[str, str], None]


@pytest.fixture
def stores() -> HitlStoresUnderTest:
    return HitlStoresUnderTest(
        cases=InMemoryCaseStore(),
        decisions=InMemoryDecisionStore(),
        notes=InMemoryInvestigationNoteStore(),
        seed_alert=lambda _run_id, _alert_id: None,
    )


@pytest.mark.parametrize(
    ("action", "expected_outcome"),
    [("approve", "GREEN"), ("reject", "RED"), ("request_documents", "AMBER")],
)
def test_c0_reviewer_decision_action_mapping(
    action: ReviewerAction, expected_outcome: str
) -> None:
    d = Decision(
        case_id="case-1",
        outcome=ACTION_OUTCOME[action],
        decided_by="reviewer",
        rule_trace=[],
        flags=["FACE_MISMATCH"],
        policy_version="v1-draft",
        reviewer_id="rev-1",
        reason_code="MANUAL_MATCH",
        action=action,
    )
    assert d.outcome == expected_outcome


def test_c0_decision_validator_enforces_policy_and_reviewer_invariants() -> None:
    with pytest.raises(ValidationError):
        Decision(
            case_id="case-1",
            outcome="GREEN",
            decided_by="policy",
            rule_trace=[],
            flags=[],
            policy_version="v1-draft",
            reviewer_id="rev-1",
        )
    with pytest.raises(ValidationError):
        Decision(
            case_id="case-1",
            outcome="GREEN",
            decided_by="reviewer",
            rule_trace=[],
            flags=[],
            policy_version="v1-draft",
            reviewer_id="   ",
            reason_code="OK",
            action="approve",
        )
    with pytest.raises(ValidationError):
        Decision(
            case_id="case-1",
            outcome="RED",
            decided_by="reviewer",
            rule_trace=[],
            flags=[],
            policy_version="v1-draft",
            reviewer_id="rev-1",
            reason_code="WRONG_OUTCOME",
            action="approve",
        )


def test_case_open_for_alert_is_idempotent_and_queues(
    stores: HitlStoresUnderTest,
) -> None:
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    alert_id = f"aml-{uuid.uuid4().hex[:8]}"
    stores.seed_alert(run_id, alert_id)

    first, created1 = stores.cases.open_for_alert(
        run_id=run_id, alert_id=alert_id, opened_at=T0
    )
    second, created2 = stores.cases.open_for_alert(
        run_id=run_id, alert_id=alert_id, opened_at=T1
    )

    assert created1 is True
    assert created2 is False
    assert first == second
    assert first.kind == "transaction_alert"
    assert first.status == "open"
    assert stores.cases.get(first.case_id) == first
    queued = stores.cases.list_queue(kind="transaction_alert", status="open")
    assert any(c.case_id == first.case_id for c in queued)


def test_claim_and_record_reviewer_decision_closes_case(
    stores: HitlStoresUnderTest,
) -> None:
    cid = f"case-onb-{uuid.uuid4().hex[:8]}"
    opened = stores.cases.open_for_applicant(
        case_id=cid, applicant_id=f"user-{uuid.uuid4().hex[:8]}", opened_at=T0
    )
    assert opened.kind == "onboarding" and opened.status == "open"

    claimed = stores.cases.claim(cid, "rev-42")
    assert claimed.status == "in_review"
    assert claimed.assigned_to == "rev-42"

    updated, decision, did = record_reviewer_decision(
        case_id=cid,
        reviewer_id="rev-42",
        action="reject",
        reason_code="FORGERY_CONFIRMED",
        cases=stores.cases,
        decisions=stores.decisions,
        audit=InMemoryAuditLog(),
        flags=["FORGED_DOCUMENT"],
    )

    assert updated.status == "decided"
    assert updated.decision_id == did
    assert decision.outcome == "RED"
    assert stores.decisions.get(did) == decision
    assert stores.decisions.for_case(cid) == [decision]

    with pytest.raises(CaseAlreadyDecidedError):
        stores.cases.claim(cid, "rev-99")
    with pytest.raises(CaseAlreadyDecidedError):
        record_reviewer_decision(
            case_id=cid,
            reviewer_id="rev-99",
            action="approve",
            reason_code="OVERRIDE",
            cases=stores.cases,
            decisions=stores.decisions,
            audit=InMemoryAuditLog(),
        )


def test_missing_case_raises_case_not_found(stores: HitlStoresUnderTest) -> None:
    with pytest.raises(CaseNotFoundError):
        stores.cases.claim("missing-case", "rev-1")
    with pytest.raises(CaseNotFoundError):
        record_reviewer_decision(
            case_id="missing-case",
            reviewer_id="rev-1",
            action="approve",
            reason_code="OK",
            cases=stores.cases,
            decisions=stores.decisions,
            audit=InMemoryAuditLog(),
        )


def test_investigation_notes_are_append_only_per_alert(
    stores: HitlStoresUnderTest,
) -> None:
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    alert_id = f"aml-{uuid.uuid4().hex[:8]}"
    stores.seed_alert(run_id, alert_id)

    note = InvestigationNote(
        note_id=f"note-{uuid.uuid4().hex[:8]}",
        alert_id=alert_id,
        facts=InvestigationFacts(
            account_id="bank/demo",
            sent_count=1,
            received_count=0,
            counterparty_count=1,
            sent_totals=[
                InvestigationAmount(amount=Decimal("1456413.16"), currency="Rupee")
            ],
            received_totals=[],
            related_accounts=["bank/peer"],
            related_total_paths=None,
        ),
        reasons=[],
        summary="Tổng tiền gửi là 1456413.16 Rupee.",
        tool_call_ids=["call-1"],
        prompt_version="investigator_system/v2",
        provenance_checked=True,
    )
    stores.notes.add(note, run_id=run_id)
    assert stores.notes.for_alert(alert_id, run_id=run_id) == [note]
    assert stores.notes.add(note, run_id=run_id) == note
    assert stores.notes.for_alert(alert_id, run_id=run_id) == [note]
    with pytest.raises(ValueError):
        stores.notes.add(note.model_copy(update={"summary": None}), run_id=run_id)
