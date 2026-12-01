"""The copilot's turn record (`chat_turn`) and the reviewer's feedback on it. The data layer
only; the routes are `app/api/routes/chat.py`.

Two records, two jobs. `chat_turn` is the reviewer-facing record a rating attaches to: the
guardrail's verdict, the tools called, the answer, the latency and the trace. The audit is
the hash-chained `audit_event` (`SqlAuditLog`), where the route appends `copilot.chat` and
`copilot.feedback`; nothing here writes it.

The reviewer's question is not stored (D-055). The answer and the feedback comment go through
`ekyc.agent.copilot.evidence.contains_pii`; a text it flags is stored as `REDACTED` and
`pii_redacted` is set.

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
from ekyc.agent.copilot.evidence import contains_pii

REDACTED: Final = "[đã ẩn: phát hiện thông tin cá nhân]"
RATINGS: Final = ("up", "down")
FeedbackOutcome = Literal["saved", "not_found"]


def _redact(text: str) -> tuple[str, bool]:
    """`text`, or `REDACTED` when it holds personal data, and whether it was hidden."""
    return (REDACTED, True) if contains_pii(text) else (text, False)


def save_turn(
    session: Session,
    *,
    message_id: str,
    session_id: str,
    guardrail_allowed: bool,
    guardrail_category: str,
    response_status: str,
    tools_called: list[dict[str, Any]],
    output_guardrail_passed: bool,
    output_guardrail_issues: list[Any],
    answer_markdown: str,
    latency_ms: int,
    reviewer_id: uuid.UUID,
    trace_id: str,
) -> ChatTurn:
    """Add the turn's row and flush it; the caller commits."""
    stored_answer, answer_hidden = _redact(answer_markdown)
    row = ChatTurn(
        message_id=message_id,
        session_id=session_id,
        reviewer_id=reviewer_id,
        guardrail_allowed=guardrail_allowed,
        guardrail_category=guardrail_category,
        response_status=response_status,
        tools_called=tools_called,
        output_guardrail_passed=output_guardrail_passed,
        output_guardrail_issues=output_guardrail_issues,
        answer_markdown=stored_answer,
        latency_ms=latency_ms,
        trace_id=trace_id,
        pii_redacted=answer_hidden,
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
