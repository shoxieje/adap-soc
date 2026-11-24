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
