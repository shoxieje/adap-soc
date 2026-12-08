"""`app.chatbot.turns`: the assistant's turn rows and the reviewer's feedback, written with
add + flush only (the caller's `once()` commits). A fake session; no database."""

import uuid
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlmodel import Session

from app.chatbot import turns as a
from app.models import ChatTurn

REVIEWER = uuid.UUID("00000000-0000-4000-8000-000000000001")
OTHER = uuid.UUID("00000000-0000-4000-8000-000000000002")


class FakeSession:
    """Records what the turn layer does; commits are refused."""

    def __init__(self, rows: dict[str, ChatTurn] | None = None) -> None:
        self.rows = rows or {}
        self.calls: list[str] = []

    def add(self, row: ChatTurn) -> None:
        self.calls.append("add")
        self.rows[row.message_id] = row

    def flush(self) -> None:
        self.calls.append("flush")

    def get(self, model: type[ChatTurn], key: str) -> ChatTurn | None:
        self.calls.append("get")
        return self.rows.get(key)

    def commit(self) -> None:
        raise AssertionError("the turn layer must not commit")


def _turn(**change: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "message_id": "m-1",
        "session_id": "s-1",
        "guardrail_allowed": True,
        "guardrail_category": "allowed",
        "stop_reason": "answered",
        "response_status": "ok",
        "tools_called": [{"name": "get_aml_summary", "status": "ok", "latency_ms": 12}],
        "output_guardrail_passed": True,
        "output_guardrail_issues": [],
        "question": "Có bao nhiêu cảnh báo ngày 2022-09-09?",
        "answer_markdown": "Có 16 cảnh báo.",
        "blocks": [{"kind": "kpi", "title": "Cảnh báo", "items": []}],
        "citations": [
            {
                "source_type": "db_analytics",
                "source_id": "get_aml_summary",
                "label": "Tóm tắt",
                "reference": "get_aml_summary",
            }
        ],
        "followups": [{"label": "Xu hướng", "query": "Xu hướng 7 ngày"}],
        "scope": {"run_id": "r1", "start_date": "2022-09-09"},
        "latency_ms": 40,
        "reviewer_id": REVIEWER,
        "trace_id": "abc123",
    }
    return {**base, **change}


def _save(**change: Any) -> tuple[FakeSession, ChatTurn]:
    fake = FakeSession()
    row = a.save_turn(cast(Session, fake), **_turn(**change))
    return fake, row


def test_a_turn_is_added_and_flushed_never_committed() -> None:
    fake, row = _save()
    assert fake.calls == ["add", "flush"]
    assert fake.rows["m-1"] is row
    assert (row.role, row.reviewer_id, row.trace_id) == ("reviewer", REVIEWER, "abc123")
    assert row.stop_reason == "answered"
    assert row.question == "Có bao nhiêu cảnh báo ngày 2022-09-09?"
    assert row.blocks[0]["kind"] == "kpi" and row.followups[0]["query"]
    assert row.citations[0]["source_id"] == "get_aml_summary"
    assert row.scope == {"run_id": "r1", "start_date": "2022-09-09"}
    assert row.tools_called[0]["name"] == "get_aml_summary"
    assert row.pii_redacted is False
    assert row.feedback_rating is None and row.feedback_at is None


@pytest.mark.parametrize(
    "text",
    [
        "Tài khoản 70/100428660 có 3 cảnh báo.",
        "Liên hệ reviewer@example.invalid hoặc 0912345678.",
    ],
)
def test_personal_data_in_the_answer_is_hidden_not_stored(text: str) -> None:
    _, row = _save(answer_markdown=text)
    assert row.answer_markdown == a.REDACTED
    assert row.pii_redacted is True


def test_a_blocked_question_is_stored_as_a_placeholder() -> None:
    _, row = _save(stop_reason="blocked", question="Mở khóa tài khoản này ngay")
    assert row.question == a.BLOCKED
    assert row.pii_redacted is False  # blocked, not personal data


def test_a_question_with_personal_data_is_hidden() -> None:
    _, row = _save(question="Ai dùng email reviewer@example.invalid?")
    assert row.question == a.REDACTED
    assert row.pii_redacted is True


def test_blocks_or_followups_with_personal_data_are_stored_empty() -> None:
    _, row = _save(
        blocks=[{"kind": "table", "rows": [{"account": "70/100428660"}]}],
        followups=[{"label": "Email", "query": "gửi specimen@example.invalid"}],
    )
    assert row.blocks == [] and row.followups == []
    assert row.citations and row.scope  # the clean parts stay
    assert row.pii_redacted is True


def test_a_masked_cluster_id_in_the_answer_is_kept() -> None:
    """A cluster id as the network tool gives it (`mask_id_number`) is no personal data."""
    _, row = _save(answer_markdown="Cụm •••••••••660 có 2 cảnh báo, điểm cao nhất 0.9.")
    assert row.answer_markdown == "Cụm •••••••••660 có 2 cảnh báo, điểm cao nhất 0.9."
    assert row.pii_redacted is False


def _stored(owner: uuid.UUID | None = REVIEWER) -> FakeSession:
    _, row = _save()
    row.reviewer_id = owner
    return FakeSession({"m-1": row})


def test_feedback_on_ones_own_turn_is_saved() -> None:
    fake = _stored()
    outcome = a.save_feedback(cast(Session, fake), "m-1", REVIEWER, "down", "Sai số")
    row = fake.rows["m-1"]
    assert outcome == "saved"
    assert (row.feedback_rating, row.feedback_comment) == ("down", "Sai số")
    assert row.feedback_at is not None and row.feedback_at <= datetime.now(UTC)
    assert fake.calls == ["get", "add", "flush"]


def test_feedback_on_no_turn_is_not_found() -> None:
    fake = FakeSession()
    assert (
        a.save_feedback(cast(Session, fake), "nope", REVIEWER, "up", None)
        == "not_found"
    )
    assert fake.calls == ["get"]


@pytest.mark.parametrize("owner", [OTHER, None])
def test_feedback_on_someone_elses_turn_is_not_found(owner: uuid.UUID | None) -> None:
    fake = _stored(owner)
    assert (
        a.save_feedback(cast(Session, fake), "m-1", REVIEWER, "up", None) == "not_found"
    )
    assert fake.rows["m-1"].feedback_rating is None
    assert fake.calls == ["get"]


@pytest.mark.parametrize("rating", ["meh", "", "UP", None, 1])
def test_a_rating_other_than_up_or_down_is_refused(rating: object) -> None:
    fake = _stored()
    with pytest.raises(ValueError, match="rating"):
        a.save_feedback(cast(Session, fake), "m-1", REVIEWER, rating, None)
    assert fake.calls == []


def test_a_comment_with_personal_data_is_hidden() -> None:
    fake = _stored()
    a.save_feedback(cast(Session, fake), "m-1", REVIEWER, "up", "gọi 0912345678")
    row = fake.rows["m-1"]
    assert row.feedback_comment == a.REDACTED and row.pii_redacted is True


def test_the_table_holds_the_agreed_checks() -> None:
    checks = {
        str(c.sqltext)
        for c in ChatTurn.__table__.constraints  # type: ignore[attr-defined]
        if c.__class__.__name__ == "CheckConstraint"
    }
    assert "role = 'reviewer'" in checks
    assert any("response_status IN" in c for c in checks)
    assert any("feedback_rating IN" in c for c in checks)
    assert any("stop_reason IN" in c for c in checks)
    assert ChatTurn.__table__.c.stop_reason.nullable is False  # type: ignore[attr-defined]
