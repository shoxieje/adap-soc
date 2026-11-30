"""The chatbot's audit: one row a copilot turn (`chatbot_audit_logs`) and the reviewer's
feedback on it. The data layer only; the routes are the chatbot lead's.

Both writes add and flush, never commit: the route wraps them in `once()`
(`app/api/idempotency.py`, D-039), which commits with the rest of the request.

Personal data: the query, the answer and the feedback comment go through
`ekyc.agent.copilot.evidence.contains_pii`, the copilot's own detector (e-mail, phone, ID or
account numbers, name or address fields). A text it flags is stored as `REDACTED`, never as
written, and `pii_redacted` is set. How long the rows are kept, and whether a turn also goes
into the hash-chained `audit_event`, is the Lead's to decide.

`save_feedback` answers `"saved"`, `"not_found"` (no such message) or `"forbidden"` (another
reviewer's message, or one whose reviewer was deleted), for the route to turn into 200, 404
or 403. A rating other than `up` or `down` is a `ValueError`.
"""

import uuid
from datetime import UTC, datetime
from typing import Any, Final, Literal

from sqlmodel import Session

from app.models import ChatbotAuditLog
from ekyc.agent.copilot.evidence import contains_pii

REDACTED: Final = "[đã ẩn: phát hiện thông tin cá nhân]"
RATINGS: Final = ("up", "down")
FeedbackOutcome = Literal["saved", "not_found", "forbidden"]


def _redact(text: str) -> tuple[str, bool]:
    """`text`, or `REDACTED` when it holds personal data, and whether it was hidden."""
    return (REDACTED, True) if contains_pii(text) else (text, False)


def save_audit_log(
    session: Session,
    *,
    message_id: str,
    session_id: str,
    query: str,
    guardrail_allowed: bool,
    guardrail_category: str,
    response_status: str,
    tools_called: list[dict[str, Any]],
    output_guardrail_passed: bool,
    output_guardrail_issues: list[Any],
    answer_markdown: str,
    latency_ms: int,
    reviewer_id: uuid.UUID,
    trace_id: str | None = None,
) -> ChatbotAuditLog:
    """Add the turn's audit row and flush it; the caller commits."""
    if not isinstance(reviewer_id, uuid.UUID):
        raise TypeError("reviewer_id must be the reviewer's UUID")
    stored_query, query_hidden = _redact(query)
    stored_answer, answer_hidden = _redact(answer_markdown)
    row = ChatbotAuditLog(
        message_id=message_id,
        session_id=session_id,
        reviewer_id=reviewer_id,
        query=stored_query,
        guardrail_allowed=guardrail_allowed,
        guardrail_category=guardrail_category,
        response_status=response_status,
        tools_called=tools_called,
        output_guardrail_passed=output_guardrail_passed,
        output_guardrail_issues=output_guardrail_issues,
        answer_markdown=stored_answer,
        latency_ms=latency_ms,
        trace_id=trace_id,
        pii_redacted=query_hidden or answer_hidden,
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
    row = session.get(ChatbotAuditLog, message_id)
    if row is None:
        return "not_found"
    if row.reviewer_id != reviewer_id:
        return "forbidden"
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
