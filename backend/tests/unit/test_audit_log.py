"""Unit tests for the hash-chained audit log and chain verifier."""

from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest

from ekyc.audit.log import (
    GENESIS_HASH,
    ChainBreak,
    InMemoryAuditLog,
    compute_event_hash,
    compute_payload_hash,
    verify_chain,
)
from ekyc.contracts.audit import AuditEvent
from ekyc.hitl.store import InMemoryCaseStore, InMemoryDecisionStore
from ekyc.service.review import record_reviewer_decision

UTC7 = timezone(timedelta(hours=7))


def test_in_memory_audit_chain_links_from_genesis_and_normalizes_tz() -> None:
    log = InMemoryAuditLog()
    e0 = log.append(
        actor="system:replay",
        event_type="replay.day_advanced",
        payload={"run_id": "r1", "alerts": 2},
        trace_id="trace-a",
        at=datetime(2026, 11, 22, 17, 0, 0, tzinfo=UTC7),
    )
    e1 = log.append(
        actor="reviewer:rev-1",
        event_type="reviewer.decided",
        payload={"case_id": "c1", "outcome": "RED"},
        trace_id="trace-b",
        at=datetime(2026, 11, 22, 10, 5, 0, tzinfo=UTC),
    )

    assert e0.seq == 0 and e0.prev_hash == GENESIS_HASH
    assert e1.seq == 1 and e1.prev_hash == e0.hash
    assert e0.at.utcoffset() == timedelta(0)
    payloads = {
        e.payload_ref: log.get_payload(e.payload_ref) for e in log.iter_events()
    }
    assert verify_chain(log.iter_events(), payloads) is None


def test_verify_chain_catches_tampering_gaps_and_allows_pdpa_erasure() -> None:
    log = InMemoryAuditLog()
    e0 = log.append(actor="a", event_type="t0", payload={"x": 1})
    e1 = log.append(actor="b", event_type="t1", payload={"x": 2})
    events = log.iter_events()
    payloads: dict[str, dict[str, Any] | None] = {
        e.payload_ref: log.get_payload(e.payload_ref) for e in events
    }

    # PDPA erasure leaves the cryptographic envelope intact.
    assert log.erase_payload(e0.payload_ref) is True
    assert log.erase_payload(e0.payload_ref) is False
    payloads[e0.payload_ref] = None
    assert verify_chain(events, payloads) is None

    # Gap in seq
    assert verify_chain([e0, e1.model_copy(update={"seq": 2})]) == ChainBreak(
        1, "expected seq 1, got 2"
    )
    # Tampered event field
    assert verify_chain([e0, e1.model_copy(update={"actor": "evil"})]) == ChainBreak(
        1, "event hash mismatch"
    )
    # Tampered payload bytes
    bad_payloads = dict(payloads)
    bad_payloads[e1.payload_ref] = {"x": 999}
    assert verify_chain(events, bad_payloads) == ChainBreak(1, "payload_hash mismatch")


def test_naive_timestamp_is_rejected() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        compute_event_hash(
            seq=0,
            at=datetime(2026, 11, 22, 10, 0),
            actor="a",
            event_type="t",
            payload_ref="ref-1",
            payload_hash=compute_payload_hash({"a": 1}),
            trace_id=None,
            prev_hash=GENESIS_HASH,
        )


def test_record_reviewer_decision_appends_audit_event() -> None:
    cases = InMemoryCaseStore()
    decisions = InMemoryDecisionStore()
    audit = InMemoryAuditLog()
    cases.open_for_applicant(
        case_id="case-audit-1",
        applicant_id="user-1",
        opened_at=datetime(2026, 11, 22, 9, 0, tzinfo=UTC),
    )

    _, decision, did = record_reviewer_decision(
        case_id="case-audit-1",
        reviewer_id="rev-7",
        action="approve",
        reason_code="VERIFIED_OK",
        cases=cases,
        decisions=decisions,
        audit=audit,
    )

    events = audit.iter_events()
    assert len(events) == 1
    assert isinstance(events[0], AuditEvent)
    assert events[0].actor == "reviewer:rev-7"
    assert events[0].type == "reviewer.decided"
    payload = audit.get_payload(events[0].payload_ref)
    assert payload == {
        "case_id": "case-audit-1",
        "decision_id": did,
        "action": "approve",
        "outcome": decision.outcome,
        "reason_code": "VERIFIED_OK",
    }
