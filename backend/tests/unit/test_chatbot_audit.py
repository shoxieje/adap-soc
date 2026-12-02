"""`app.chatbot.audit`: the chatbot's audit rows and the reviewer's feedback, written with
add + flush only (the caller's `once()` commits). A fake session; no database."""

import uuid
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlmodel import Session

from app.chatbot import audit as a
from app.models import ChatbotAuditLog

REVIEWER = uuid.UUID("00000000-0000-4000-8000-000000000001")
OTHER = uuid.UUID("00000000-0000-4000-8000-000000000002")


class FakeSession:
    """Records what the audit layer does; commits are refused."""

    def __init__(self, rows: dict[str, ChatbotAuditLog] | None = None) -> None:
        self.rows = rows or {}
        self.calls: list[str] = []

    def add(self, row: ChatbotAuditLog) -> None:
        self.calls.append("add")
        self.rows[row.message_id] = row

    def flush(self) -> None:
        self.calls.append("flush")

    def get(self, model: type[ChatbotAuditLog], key: str) -> ChatbotAuditLog | None:
        self.calls.append("get")
        return self.rows.get(key)

    def commit(self) -> None:
        raise AssertionError("the audit layer must not commit")


def _turn(**change: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "message_id": "m-1",
        "session_id": "s-1",
        "query": "Tóm tắt cảnh báo AML ngày 2022-09-07",
        "guardrail_allowed": True,
        "guardrail_category": "ALLOWED_DATA_SUMMARY",
        "response_status": "ok",
        "tools_called": [{"name": "get_aml_summary", "status": "ok", "latency_ms": 12}],
        "output_guardrail_passed": True,
        "output_guardrail_issues": [],
        "answer_markdown": "Có 16 cảnh báo.",
        "latency_ms": 40,
        "reviewer_id": REVIEWER,
    }
    return {**base, **change}


def _save(**change: Any) -> tuple[FakeSession, ChatbotAuditLog]:
    fake = FakeSession()
    row = a.save_audit_log(cast(Session, fake), **_turn(**change))
    return fake, row


def test_a_turn_is_added_and_flushed_never_committed() -> None:
    fake, row = _save(trace_id="abc123")
    assert fake.calls == ["add", "flush"]
    assert fake.rows["m-1"] is row
    assert (row.role, row.reviewer_id, row.trace_id) == ("reviewer", REVIEWER, "abc123")
    assert row.query == "Tóm tắt cảnh báo AML ngày 2022-09-07"
    assert row.tools_called[0]["name"] == "get_aml_summary"
    assert row.pii_redacted is False
    assert row.feedback_rating is None and row.feedback_at is None


@pytest.mark.parametrize(
    ("field", "text"),
    [
        ("query", "Gửi kết quả cho tôi qua reviewer@example.invalid"),
        ("query", "Khách hàng số điện thoại 0912345678 là ai?"),
        ("answer_markdown", "Tài khoản 70/100428660 có 3 cảnh báo."),
    ],
)
def test_personal_data_is_hidden_not_stored(field: str, text: str) -> None:
    _, row = _save(**{field: text})
    assert getattr(row, field) == a.REDACTED
    assert row.pii_redacted is True


def test_a_masked_cluster_id_in_the_answer_is_kept() -> None:
    """A cluster id as the network tool gives it (`mask_id_number`) is no personal data."""
    _, row = _save(answer_markdown="Cụm •••••••••660 có 2 cảnh báo, điểm cao nhất 0.9.")
    assert row.answer_markdown == "Cụm •••••••••660 có 2 cảnh báo, điểm cao nhất 0.9."
    assert row.pii_redacted is False


def test_the_reviewer_is_required() -> None:
    with pytest.raises(TypeError):
        a.save_audit_log(
            cast(Session, FakeSession()), **{**_turn(), "reviewer_id": None}
        )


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
def test_feedback_on_someone_elses_turn_is_forbidden(owner: uuid.UUID | None) -> None:
    fake = _stored(owner)
    assert (
        a.save_feedback(cast(Session, fake), "m-1", REVIEWER, "up", None) == "forbidden"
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
        for c in ChatbotAuditLog.__table__.constraints  # type: ignore[attr-defined]
        if c.__class__.__name__ == "CheckConstraint"
    }
    assert "role = 'reviewer'" in checks
    assert any("response_status IN" in c for c in checks)
    assert any("feedback_rating IN" in c for c in checks)
