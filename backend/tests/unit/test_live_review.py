"""Unit tests for live-review stream tokens, step mapping, notify safety, and hub fan-out."""

import asyncio
import uuid
from typing import Any

import pytest

from app.live_review import (
    LIVE_TOKEN_TTL_S,
    LiveReviewHub,
    mint_live_token,
    notify_case,
    session_step,
    verify_live_token,
)
from app.models import OnboardingSession

SECRET = "unit-test-secret-key"


def test_live_token_round_trips() -> None:
    tok = mint_live_token("user-42", secret=SECRET, now=1_000.0)
    assert (
        verify_live_token(tok, secret=SECRET, now=1_000.0 + LIVE_TOKEN_TTL_S - 1)
        == "user-42"
    )


def test_live_token_rejects_tampering() -> None:
    tok = mint_live_token("user-42", secret=SECRET, now=1_000.0)
    payload, sig = tok.split(".")
    bad_p = ("A" if payload[0] != "A" else "B") + payload[1:]
    bad_s = ("A" if sig[0] != "A" else "B") + sig[1:]
    for candidate, key in [
        (f"{bad_p}.{sig}", SECRET),
        (f"{payload}.{bad_s}", SECRET),
        (tok, "other"),
    ]:
        with pytest.raises(ValueError):
            verify_live_token(candidate, secret=key, now=1_005.0)


def test_live_token_rejects_expiry_and_wrong_scope() -> None:
    tok = mint_live_token("user-42", secret=SECRET, now=1_000.0)
    with pytest.raises(ValueError):
        verify_live_token(tok, secret=SECRET, now=1_000.0 + LIVE_TOKEN_TTL_S)
    wrong = mint_live_token("user-42", secret=SECRET, scope="other", now=1_000.0)
    with pytest.raises(ValueError):
        verify_live_token(wrong, secret=SECRET, now=1_005.0)


def test_session_step_reflects_captures_and_status() -> None:
    s = OnboardingSession(case_id="c1", owner_id=uuid.UUID(int=1))
    assert session_step(s) == "card_front"
    s.front_capture_id = "f1"
    assert session_step(s) == "card_back"
    s.back_capture_id = "b1"
    assert session_step(s) == "face"
    s.liveness_capture_id = "l1"
    assert session_step(s) == "checking"
    for status, expected in [
        ("retake", "card_front"),
        ("submitted", "checking"),
        ("approved", "done"),
        ("in_review", "done"),
    ]:
        s.status = status
        assert session_step(s) == expected


def test_notify_case_swallows_errors_and_hub_fans_out() -> None:
    class BrokenSession:
        def begin_nested(self) -> Any:
            raise RuntimeError("db down")

    notify_case(BrokenSession(), "case-x")  # type: ignore[arg-type]

    async def run() -> None:
        hub = LiveReviewHub()
        with hub.subscribe() as q1, hub.subscribe() as q2:
            hub.publish("case-abc")
            assert q1.get_nowait() == "case-abc" and q2.get_nowait() == "case-abc"
        assert hub.subscriber_count == 0

    asyncio.run(run())


def test_drafts_are_only_captures_newer_than_the_owners_latest_session() -> None:
    from datetime import UTC, datetime, timedelta

    from app.api.routes.review_live import draft_captures
    from app.models import Capture, CaptureKind

    t0 = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
    fresh, done, retaking = uuid.UUID(int=1), uuid.UUID(int=2), uuid.UUID(int=3)

    def cap(cid: str, owner: uuid.UUID, minutes: int) -> Capture:
        return Capture(
            id=cid,
            owner_id=owner,
            kind=CaptureKind.card_front,
            created_at=t0 + timedelta(minutes=minutes),
        )

    caps = [
        cap("new-applicant", fresh, 1),  # no session yet: a draft
        cap("replaced-card", done, 0),  # superseded before the session's update
        cap("attached", done, 0),
        cap("after-approval", done, 9),  # a new attempt after the last session
        cap("retake-upload", retaking, 5),  # the retake session row already shows it
    ]
    latest = {
        done: OnboardingSession(
            case_id="c-done", owner_id=done, status="approved", updated_at=t0
        ),
        retaking: OnboardingSession(
            case_id="c-retake", owner_id=retaking, status="retake", updated_at=t0
        ),
    }

    got = draft_captures(caps, attached={"attached"}, latest_session=latest)

    assert {o: [c.id for c in cs] for o, cs in got.items()} == {
        fresh: ["new-applicant"],
        done: ["after-approval"],
    }
