"""Unit tests for retention settings, eligibility, blob cleanup, job registration, and audit erasure."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app import jobs
from app.core.config import settings
from app.privacy import (
    PRIVACY_ERASED,
    capture_blob_refs,
    delete_blobs,
    is_past_retention,
)
from ekyc.audit.log import ChainBreak, InMemoryAuditLog, verify_chain
from ekyc.capture.card import ingest_card
from ekyc.contracts.liveness import LivenessCapture, LivenessFrame
from ekyc.storage.captures import new_capture_id, save_capture
from ekyc.storage.store import ImageStore, StoreError, new_ref
from tests.media import make_jpeg


def test_retention_config_defaults() -> None:
    assert settings.RETENTION_ABANDONED_DAYS == 30
    assert settings.RETENTION_REJECTED_DAYS == 90


def test_capture_blob_refs_and_idempotent_delete(tmp_path: Path) -> None:
    store = ImageStore(tmp_path / "store", "privacy-unit-key")
    front = ingest_card(store, make_jpeg(800, 600), "front")
    back = ingest_card(store, make_jpeg(800, 600), "back")

    frame_refs = [new_ref("img"), new_ref("img")]
    for ref in frame_refs:
        store.put(ref, b"frame-bytes")
    still_ref = new_ref("img")
    store.put(still_ref, b"still-bytes")
    live = LivenessCapture(
        capture_id=new_capture_id(),
        session_nonce="nonce-1",
        challenge=["turn_left", "straight"],
        still=still_ref,
        frames=[
            LivenessFrame(t_ms=0, image=frame_refs[0]),
            LivenessFrame(t_ms=100, image=frame_refs[1]),
        ],
        decode_fps=10,
        duration_ms=200,
        width=640,
        height=480,
    )
    save_capture(store, live)

    front_refs = capture_blob_refs(store, front.capture_id)
    back_refs = capture_blob_refs(store, back.capture_id)
    live_refs = capture_blob_refs(store, live.capture_id)

    assert front_refs == [front.image, f"cap-{front.capture_id}"]
    assert back_refs == [back.image, f"cap-{back.capture_id}"]
    assert live_refs == [*frame_refs, still_ref, f"cap-{live.capture_id}"]

    all_refs = [*front_refs, *back_refs, *live_refs]
    delete_blobs(store, all_refs)
    for ref in all_refs:
        with pytest.raises(StoreError):
            store.get(ref)

    # Idempotent: missing blobs and already-deleted captures are fine.
    assert capture_blob_refs(store, live.capture_id) == []
    delete_blobs(store, all_refs)


@pytest.mark.parametrize(
    ("status", "updated_days", "decision", "expected"),
    [
        ("in_progress", 29, None, False),
        ("in_progress", 31, None, True),
        ("retake", 29, None, False),
        ("retake", 31, None, True),
        ("in_review", 5, ("reviewer", "AMBER", 29), False),
        ("in_review", 5, ("reviewer", "AMBER", 31), True),
        ("in_review", 95, ("reviewer", "RED", 89), False),
        ("in_review", 95, ("reviewer", "RED", 91), True),
        ("in_review", 400, ("policy", "RED", 400), False),
        ("approved", 400, ("policy", "GREEN", 400), False),
        ("in_review", 400, ("reviewer", "GREEN", 400), False),
    ],
    ids=[
        "in_progress_29d",
        "in_progress_31d",
        "retake_29d",
        "retake_31d",
        "reviewer_amber_29d",
        "reviewer_amber_31d",
        "reviewer_red_89d",
        "reviewer_red_91d",
        "policy_red_waiting",
        "policy_green",
        "reviewer_green",
    ],
)
def test_retention_eligibility_table(
    status: str,
    updated_days: int,
    decision: tuple[str, str, int] | None,
    expected: bool,
) -> None:
    now = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
    latest = (
        (decision[0], decision[1], now - timedelta(days=decision[2]))
        if decision is not None
        else None
    )
    assert (
        is_past_retention(
            now=now,
            status=status,
            updated_at=now - timedelta(days=updated_days),
            latest_decision=latest,
        )
        is expected
    )


def test_audit_chain_verifies_after_erasing_case_payloads_and_appending_erased_event() -> (
    None
):
    log = InMemoryAuditLog()
    e_case = log.append(
        actor="system:onboarding",
        event_type="onboarding.decided",
        payload={"case_id": "case-1", "outcome": "RED"},
    )
    e_other = log.append(
        actor="system:onboarding",
        event_type="onboarding.decided",
        payload={"case_id": "case-2", "outcome": "GREEN"},
    )
    assert log.erase_payload(e_case.payload_ref) is True
    e_erased = log.append(
        actor="system:retention",
        event_type=PRIVACY_ERASED,
        payload={"case_id": "case-1", "reason": "retention"},
    )

    events = log.iter_events()
    payloads = {e.payload_ref: log.get_payload(e.payload_ref) for e in events}
    assert payloads[e_case.payload_ref] is None
    assert payloads[e_other.payload_ref] == {"case_id": "case-2", "outcome": "GREEN"}
    assert payloads[e_erased.payload_ref] == {
        "case_id": "case-1",
        "reason": "retention",
    }
    assert verify_chain(events, payloads) is None

    tampered = {**payloads, e_erased.payload_ref: {"case_id": "case-1", "reason": "x"}}
    assert verify_chain(events, tampered) == ChainBreak(2, "payload_hash mismatch")


def test_retention_periodic_task_registered_on_checks_queue() -> None:
    key = (jobs.RETENTION_ERASE, "")
    periodic = jobs.jobs_app.periodic_registry.periodic_tasks[key]
    assert periodic.task.queue == jobs.CHECKS
    assert len(periodic.cron.split()) == 5
