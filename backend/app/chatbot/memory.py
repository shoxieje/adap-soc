"""The copilot's conversation memory, scoped to the authenticated reviewer.

A turn reads the context with no lock (`read_conversation`), runs its LLM and tool calls with
no transaction open, then saves with `advance_conversation`: one UPDATE that succeeds only
when no other turn of the same conversation saved in between (`turns` still what was read),
the optimistic check an HTTP `If-Match` makes. A turn that lost the race saves nothing.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, select

from app.models import ChatConversation


def read_conversation(
    session: Session, owner_id: UUID, session_id: str
) -> tuple[dict[str, Any], int]:
    """The conversation's context and turn count, created empty on first use; commits."""
    session.exec(
        insert(ChatConversation)
        .values(owner_id=owner_id, session_id=session_id, context={})
        .on_conflict_do_nothing()
    )
    row = session.exec(
        select(ChatConversation).where(
            ChatConversation.owner_id == owner_id,
            ChatConversation.session_id == session_id,
        )
    ).one()
    context, turns = dict(row.context), row.turns
    session.commit()
    return context, turns


def advance_conversation(
    session: Session,
    owner_id: UUID,
    session_id: str,
    *,
    read_turns: int,
    context: dict[str, Any],
) -> bool:
    """Save `context` as the next turn's, if the conversation is still at `read_turns`.
    Flushes only; the caller commits. False when another turn saved first."""
    saved = session.exec(
        update(ChatConversation)
        .where(
            col(ChatConversation.owner_id) == owner_id,
            col(ChatConversation.session_id) == session_id,
            col(ChatConversation.turns) == read_turns,
        )
        .values(context=context, turns=read_turns + 1)
    )
    return saved.rowcount == 1
