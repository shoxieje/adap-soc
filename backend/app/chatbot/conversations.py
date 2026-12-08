"""A reviewer's stored assistant conversations: list, read, rename and delete (D-055).

Every query names the owner: another reviewer's conversation is not found, so its existence
is not confirmed. A conversation with no saved turn yet (its first turn still running, failed
or overtaken) is not listed and not found. The writes flush, never commit: the route runs them
inside `once()` (D-039).
"""

from typing import Final
from uuid import UUID

from sqlalchemy import delete
from sqlmodel import Session, col, select

from app.models import ChatConversation, ChatTurn
from ekyc.contracts.chatbot_api import (
    ChatResponse,
    ChatTurnFeedback,
    Conversation,
    ConversationSummary,
    ConversationTurn,
)

UNTITLED: Final = "Cuộc trò chuyện"


def summary(row: ChatConversation) -> ConversationSummary:
    return ConversationSummary(
        id=row.session_id,
        title=row.title or UNTITLED,
        updated_at=row.updated_at,
        turn_count=row.turns,
    )


def turn_view(row: ChatTurn) -> ConversationTurn:
    """A stored turn in the shape `POST /chat` answered it."""
    feedback = (
        ChatTurnFeedback.model_validate(
            {"rating": row.feedback_rating, "comment": row.feedback_comment}
        )
        if row.feedback_rating is not None
        else None
    )
    return ConversationTurn(
        question=row.question,
        response=ChatResponse.model_validate(
            {
                "message_id": row.message_id,
                "status": row.response_status,
                "answer_markdown": row.answer_markdown,
                "blocks": row.blocks,
                "scope": row.scope,
                "followups": row.followups,
                "citations": row.citations,
                "tools_called": row.tools_called,
                "latency_ms": row.latency_ms,
            }
        ),
        feedback=feedback,
    )


def _owned(
    session: Session, owner_id: UUID, conversation_id: str
) -> ChatConversation | None:
    row = session.get(ChatConversation, (owner_id, conversation_id))
    return row if row is not None and row.turns > 0 else None


def list_conversations(session: Session, owner_id: UUID) -> list[ConversationSummary]:
    """The owner's conversations with at least one turn, newest first."""
    rows = session.exec(
        select(ChatConversation)
        .where(ChatConversation.owner_id == owner_id, col(ChatConversation.turns) > 0)
        .order_by(
            col(ChatConversation.updated_at).desc(),
            col(ChatConversation.session_id),
        )
    ).all()
    return [summary(row) for row in rows]


def read_conversation_turns(
    session: Session, owner_id: UUID, conversation_id: str
) -> Conversation | None:
    """The owner's conversation and its turns in order, or None."""
    conversation = _owned(session, owner_id, conversation_id)
    if conversation is None:
        return None
    rows = session.exec(
        select(ChatTurn)
        .where(ChatTurn.reviewer_id == owner_id, ChatTurn.session_id == conversation_id)
        .order_by(col(ChatTurn.created_at), col(ChatTurn.message_id))
    ).all()
    return Conversation(
        id=conversation.session_id,
        title=conversation.title or UNTITLED,
        turns=[turn_view(row) for row in rows],
    )


def rename_conversation(
    session: Session, owner_id: UUID, conversation_id: str, title: str
) -> ConversationSummary | None:
    """Set the owner's conversation title; flush, never commit. None when not found."""
    row = _owned(session, owner_id, conversation_id)
    if row is None:
        return None
    row.title = " ".join(title.split())
    session.add(row)
    session.flush()
    return summary(row)


def delete_conversation(session: Session, owner_id: UUID, conversation_id: str) -> bool:
    """Delete the owner's conversation and its turns; flush, never commit. False when not
    found."""
    row = _owned(session, owner_id, conversation_id)
    if row is None:
        return False
    session.exec(
        delete(ChatTurn).where(
            col(ChatTurn.reviewer_id) == owner_id,
            col(ChatTurn.session_id) == conversation_id,
        )
    )
    session.delete(row)
    session.flush()
    return True
