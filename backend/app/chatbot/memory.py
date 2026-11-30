"""Transactional copilot memory, scoped to the authenticated reviewer."""

from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, select

from app.models import ChatConversation


def locked_conversation(
    session: Session, owner_id: UUID, session_id: str
) -> ChatConversation:
    session.exec(
        insert(ChatConversation)
        .values(owner_id=owner_id, session_id=session_id, context={})
        .on_conflict_do_nothing()
    )
    return session.exec(
        select(ChatConversation)
        .where(
            ChatConversation.owner_id == owner_id,
            ChatConversation.session_id == session_id,
        )
        .with_for_update(key_share=True)
    ).one()
