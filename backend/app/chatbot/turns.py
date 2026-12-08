"""The assistant's turn record (`chat_turn`) and the reviewer's feedback on it. The data layer
only; the routes are `app/api/routes/chat.py`.

Two records, two jobs. `chat_turn` is the reviewer-facing record a rating attaches to and the
conversation history redraws from: the question, the answer, the blocks, citations,
follow-ups and scope the UI renders, the guardrail's verdict, the tools called (name,
status, latency, argument summary; never their outputs), the latency and the trace. The
audit is the hash-chained `audit_event` (`SqlAuditLog`), where the route appends
`assistant.chat` and `assistant.feedback`; nothing here writes it.

What is stored (D-055): text flagged by the shared PII check is replaced with `REDACTED`, a
blocked question with `BLOCKED`, and a list of blocks, citations or follow-ups that holds
personal data is stored empty. The rows live until the reviewer deletes the conversation
(`app/chatbot/conversations.py`); there is no time-based expiry. The model's context is the
separate, bounded `chat_conversation.context` (`app/chatbot/memory.py`).

Both writes add and flush, never commit: the route runs them inside `once()`
(`app/api/idempotency.py`, D-039), which commits with the rest of the request.

`save_feedback` answers `"saved"` or `"not_found"` (no such message, or one that is not this
reviewer's: another reviewer's turn is not found, so its existence is not confirmed). A rating
other than `up` or `down` is a `ValueError`.
"""

import uuid
from datetime import UTC, datetime
from typing import Any, Final, Literal

from sqlmodel import Session

from app.models import ChatTurn
from ekyc.agent.guardrails.pii import (
    contains_pii,
    contains_pii_value,
    contains_sensitive_field,
)
from ekyc.contracts.chatbot_api import StopReason

REDACTED: Final = "[đã ẩn: phát hiện thông tin cá nhân]"
BLOCKED: Final = "[đã ẩn: câu hỏi bị chặn]"
RATINGS: Final = ("up", "down")
FeedbackOutcome = Literal["saved", "not_found"]


def _redact(text: str) -> tuple[str, bool]:
    """`text`, or `REDACTED` when it holds personal data, and whether it was hidden."""
    return (REDACTED, True) if contains_pii(text) else (text, False)


def _holds_pii(value: object) -> bool:
    """A sensitive field name anywhere in `value`, or a personal data value in its strings."""
    if isinstance(value, str):
        return contains_pii_value(value)
    if isinstance(value, dict):
        return contains_sensitive_field(value) or any(
            _holds_pii(item) for item in value.values()
        )
    if isinstance(value, list):
        return any(_holds_pii(item) for item in value)
    return False


def stored_question(query: str, stop_reason: StopReason) -> tuple[str, bool]:
    """The question as `chat_turn` keeps it, and whether it was hidden: a placeholder for a
    blocked question or one with personal data, else the text."""
    if stop_reason == "blocked":
        return BLOCKED, True
    return _redact(query)


def save_turn(
    session: Session,
    *,
    message_id: str,
    session_id: str,
    guardrail_allowed: bool,
    guardrail_category: str,
    response_status: str,
    stop_reason: StopReason,
    tools_called: list[dict[str, Any]],
    output_guardrail_passed: bool,
    output_guardrail_issues: list[Any],
    question: str,
    answer_markdown: str,
    blocks: list[dict[str, Any]],
    citations: list[dict[str, Any]],
    followups: list[dict[str, Any]],
    scope: dict[str, Any] | None,
    latency_ms: int,
    reviewer_id: uuid.UUID,
    trace_id: str,
) -> ChatTurn:
    """Add the turn's row, redacted as the module says, and flush it; the caller commits."""
    stored_question_text, question_hidden = stored_question(question, stop_reason)
    stored_answer, answer_hidden = _redact(answer_markdown)
    hidden_parts = {
        name
        for name, value in (
            ("blocks", blocks),
            ("citations", citations),
            ("followups", followups),
            ("scope", scope),
        )
        if _holds_pii(value)
    }
    row = ChatTurn(
        message_id=message_id,
        session_id=session_id,
        reviewer_id=reviewer_id,
        guardrail_allowed=guardrail_allowed,
        guardrail_category=guardrail_category,
        response_status=response_status,
        stop_reason=stop_reason,
        tools_called=tools_called,
        output_guardrail_passed=output_guardrail_passed,
        output_guardrail_issues=output_guardrail_issues,
        question=stored_question_text,
        answer_markdown=stored_answer,
        blocks=[] if "blocks" in hidden_parts else blocks,
        citations=[] if "citations" in hidden_parts else citations,
        followups=[] if "followups" in hidden_parts else followups,
        scope=None if "scope" in hidden_parts else scope,
        latency_ms=latency_ms,
        trace_id=trace_id,
        pii_redacted=(question_hidden and stop_reason != "blocked")
        or answer_hidden
        or bool(hidden_parts),
    )
    session.add(row)
    session.flush()
    return row


def save_feedback(
    session: Session,
    message_id: str,
    reviewer_id: uuid.UUID,
    rating: object,
    comment: str | None,
) -> FeedbackOutcome:
    """Set the reviewer's rating and comment on their own turn; flush, never commit."""
    if rating not in RATINGS:
        raise ValueError(f"rating must be one of {RATINGS}: {rating!r}")
    row = session.get(ChatTurn, message_id)
    if row is None or row.reviewer_id != reviewer_id:
        return "not_found"
    hidden = False
    if comment is not None:
        comment, hidden = _redact(comment)
    row.feedback_rating = str(rating)
    row.feedback_comment = comment
    row.feedback_at = datetime.now(UTC)
    row.pii_redacted = row.pii_redacted or hidden
    session.add(row)
    session.flush()
    return "saved"
