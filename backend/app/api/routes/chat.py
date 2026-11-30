"""Reviewer chat API backed by the Phase 1 synthetic tool registry."""

from collections.abc import Callable
from datetime import date
from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg.errors import LockNotAvailable
from sqlalchemy.exc import OperationalError
from sqlmodel import Session

from app.api.deps import ReviewerUser, SessionDep
from app.api.idempotency import IdempotencyKey, once, request_hash
from app.chatbot.memory import locked_conversation
from app.chatbot.mock_tools import (
    MOCK_BUSINESS_DATES,
    MOCK_FILE_DATES,
    MOCK_TOOL_REGISTRY,
)
from app.chatbot.registry import build_tool_registry
from app.chatbot.tools_knowledge import (
    get_aml_rule_detail,
    list_aml_rules,
    lookup_banking_term,
)
from app.llm import configured_llm
from app.stores.audit import SqlAuditLog
from ekyc.contracts.chatbot import CalendarMode
from ekyc.contracts.chatbot_api import ChatRequest, ChatResponse
from ekyc.service.copilot import run_chat

router = APIRouter(tags=["copilot"])
_TOOLS: dict[str, Callable[..., dict[str, Any]]] = {
    **MOCK_TOOL_REGISTRY,
    "list_aml_rules": list_aml_rules,
    "get_aml_rule_detail": get_aml_rule_detail,
    "lookup_banking_term": lookup_banking_term,
}
_LAST_DAYS: dict[CalendarMode, date] = {
    "business": date.fromisoformat(MOCK_BUSINESS_DATES[-1]),
    "file": date.fromisoformat(MOCK_FILE_DATES[-1]),
}


def record_chat(session: Session, owner_id: UUID, reply: ChatResponse) -> None:
    SqlAuditLog(session).append(
        actor=f"user:{owner_id}",
        event_type="copilot.chat",
        payload={
            "message_id": reply.message_id,
            "status": reply.status,
            "tools": [call.model_dump(mode="json") for call in reply.tools_called],
            "mock": True,
        },
    )


@router.post("/chat")
def chat(
    session: SessionDep, reviewer: ReviewerUser, body: ChatRequest, key: IdempotencyKey
) -> ChatResponse:
    owner_id = reviewer.id

    def work() -> ChatResponse:
        conversation = locked_conversation(session, owner_id, body.session_id)
        tools = {**_TOOLS, **build_tool_registry(session)}
        with configured_llm() as llm:
            reply, conversation.context = run_chat(
                body,
                llm=llm,
                tools=tools,
                last_days=_LAST_DAYS,
                context=conversation.context,
            )
        record_chat(session, owner_id, reply)
        return reply

    try:
        return cast(
            ChatResponse,
            once(
                session,
                owner_id=owner_id,
                scope="copilot.chat",
                key=key,
                request=request_hash(body.session_id, body.query),
                work=work,
            ),
        )
    except OperationalError as exc:
        if isinstance(exc.orig, LockNotAvailable):
            raise HTTPException(
                status_code=409, detail={"code": "IDEMPOTENCY_IN_PROGRESS"}
            ) from exc
        raise
