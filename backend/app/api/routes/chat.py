"""Reviewer chat and idempotent feedback API."""

from collections.abc import Callable
from datetime import date
from functools import cache
from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg.errors import LockNotAvailable
from sqlalchemy.exc import OperationalError
from sqlmodel import Session

from app.api.deps import ReviewerUser, SessionDep
from app.api.idempotency import IdempotencyKey, once, request_hash
from app.chatbot._common import snapshot_from_session
from app.chatbot.memory import locked_conversation
from app.chatbot.mock_tools import (
    MOCK_BUSINESS_DATES,
    MOCK_FILE_DATES,
    MOCK_TOOL_REGISTRY,
)
from app.chatbot.registry import build_tool_registry
from app.chatbot.tools_knowledge import (
    get_aml_rule_detail,
    glossary,
    list_aml_rules,
    lookup_banking_term,
)
from app.chatbot.tools_web import search_banking_web
from app.llm import configured_llm
from app.stores.audit import SqlAuditLog
from ekyc.agent.copilot.router import RoutingCatalog
from ekyc.contracts.chatbot import CalendarMode
from ekyc.contracts.chatbot_api import (
    ChatFeedbackRequest,
    ChatFeedbackResponse,
    ChatRequest,
    ChatResponse,
)
from ekyc.risk.aml.fx import load_fx
from ekyc.service.copilot import run_chat

router = APIRouter(tags=["copilot"])
_TOOLS: dict[str, Callable[..., dict[str, Any]]] = {
    **MOCK_TOOL_REGISTRY,
    "list_aml_rules": list_aml_rules,
    "get_aml_rule_detail": get_aml_rule_detail,
    "lookup_banking_term": lookup_banking_term,
    "search_banking_web": search_banking_web,
}


@cache
def routing_catalog() -> RoutingCatalog:
    terms = glossary()
    return RoutingCatalog(
        rule_ids=tuple(row["rule_id"] for row in list_aml_rules()["data"]["rules"]),
        glossary_aliases=tuple(
            sorted(
                {alias for term in terms for alias in (term.term_vi, *term.aliases)},
                key=lambda alias: (-len(alias), alias),
            )
        ),
        term_names={term.term_id: term.term_vi for term in terms},
        currencies=tuple(load_fx()),
    )


def _replay_dates(session: Session) -> tuple[dict[CalendarMode, date], date | None]:
    clock = snapshot_from_session(session)
    if clock is not None and clock.last_day is not None:
        return (
            {
                "file": clock.last_day,
                "business": clock.shown(clock.last_day, "business"),
            },
            next(iter(clock.replay_days), None),
        )
    return (
        {
            "business": date.fromisoformat(MOCK_BUSINESS_DATES[-1]),
            "file": date.fromisoformat(MOCK_FILE_DATES[-1]),
        },
        date.fromisoformat(MOCK_FILE_DATES[0]),
    )


def record_chat(session: Session, owner_id: UUID, reply: ChatResponse) -> None:
    SqlAuditLog(session).append(
        actor=f"user:{owner_id}",
        event_type="copilot.chat",
        payload={
            "message_id": reply.message_id,
            "status": reply.status,
            "tools": [call.model_dump(mode="json") for call in reply.tools_called],
            "sources": [citation.reference for citation in reply.citations],
        },
    )


@router.post("/chat")
def chat(
    session: SessionDep, reviewer: ReviewerUser, body: ChatRequest, key: IdempotencyKey
) -> ChatResponse:
    owner_id = reviewer.id

    def work() -> ChatResponse:
        conversation = locked_conversation(session, owner_id, body.session_id)
        last_days, first_file_day = _replay_dates(session)
        tools = {**_TOOLS, **build_tool_registry(session)}
        with configured_llm() as llm:
            reply, conversation.context = run_chat(
                body,
                llm=llm,
                tools=tools,
                last_days=last_days,
                first_file_day=first_file_day,
                context=conversation.context,
                catalog=routing_catalog(),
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


@router.post("/feedback")
def feedback(
    session: SessionDep,
    reviewer: ReviewerUser,
    body: ChatFeedbackRequest,
    key: IdempotencyKey,
) -> ChatFeedbackResponse:
    def work() -> ChatFeedbackResponse:
        try:
            message_id = str(UUID(body.message_id))
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail={"code": "INVALID_MESSAGE_ID"}
            ) from exc
        SqlAuditLog(session).append(
            actor=f"user:{reviewer.id}",
            event_type="copilot.feedback",
            payload={
                "message_id": message_id,
                "rating": body.rating,
                # Free text can contain names and addresses even without recognizable PII patterns.
                "comment": "[đã ẩn]" if body.comment and body.comment.strip() else None,
            },
        )
        return ChatFeedbackResponse(saved=True, message_id=message_id)

    return cast(
        ChatFeedbackResponse,
        once(
            session,
            owner_id=reviewer.id,
            scope="copilot.feedback",
            key=key,
            request=request_hash(body.model_dump_json()),
            work=work,
        ),
    )
