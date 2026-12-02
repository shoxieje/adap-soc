"""Reviewer chat and idempotent feedback API."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from functools import cache
from typing import cast
from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg.errors import LockNotAvailable
from sqlalchemy.exc import OperationalError
from sqlmodel import Session

from app.api.deps import ReviewerUser, SessionDep
from app.api.idempotency import IdempotencyKey, once, request_hash
from app.chatbot._common import snapshot_from_session
from app.chatbot.audit import save_audit_log, save_feedback
from app.chatbot.memory import locked_conversation
from app.chatbot.mock_tools import MOCK_BUSINESS_DATES, MOCK_FILE_DATES
from app.chatbot.registry import build_tool_registry
from app.chatbot.tools_knowledge import glossary, list_aml_rules
from app.chatbot.tools_legal import corpus_library
from app.llm import configured_llm
from app.stores.audit import SqlAuditLog
from ekyc.agent.copilot.router import LegalSource, RoutingCatalog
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


@cache
def routing_catalog() -> RoutingCatalog:
    terms = glossary()
    glossary_names = {
        alias: term.term_vi
        for term in terms
        for alias in (term.term_vi, *term.aliases, term.term_en)
        if alias.strip()
    }
    short_names = {
        "LPCRT_2022": ("Luật PCRT",),
        "TT27_2025": ("Thông tư 27", "TT 27"),
        "QD11_2023": ("Quyết định 11", "QĐ 11"),
    }
    return RoutingCatalog(
        rule_ids=tuple(row["rule_id"] for row in list_aml_rules()["data"]["rules"]),
        glossary_aliases=tuple(
            sorted(
                glossary_names,
                key=lambda alias: (-len(alias), alias),
            )
        ),
        term_names={term.term_id: term.term_vi for term in terms},
        currencies=tuple(load_fx()),
        glossary_names=glossary_names,
        legal_documents=tuple(
            LegalSource(
                doc.doc_id,
                doc.url,
                (
                    doc.doc_id,
                    doc.doc_number,
                    doc.title,
                    *short_names.get(doc.doc_id, ()),
                ),
            )
            for doc in corpus_library().documents
        ),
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


@contextmanager
def _idempotency_lock() -> Iterator[None]:
    try:
        yield
    except OperationalError as exc:
        if isinstance(exc.orig, LockNotAvailable):
            raise HTTPException(
                status_code=409, detail={"code": "IDEMPOTENCY_IN_PROGRESS"}
            ) from exc
        raise


@router.post("/chat")
def chat(
    session: SessionDep, reviewer: ReviewerUser, body: ChatRequest, key: IdempotencyKey
) -> ChatResponse:
    owner_id = reviewer.id

    def work() -> ChatResponse:
        conversation = locked_conversation(session, owner_id, body.session_id)
        last_days, first_file_day = _replay_dates(session)
        tools = build_tool_registry(session)
        with configured_llm() as llm:
            reply, conversation.context, audit = run_chat(
                body,
                llm=llm,
                tools=tools,
                last_days=last_days,
                first_file_day=first_file_day,
                context=conversation.context,
                catalog=routing_catalog(),
            )
        save_audit_log(
            session,
            message_id=reply.message_id,
            session_id=body.session_id,
            query=body.query,
            guardrail_allowed=audit.guardrail_allowed,
            guardrail_category=audit.guardrail_category,
            response_status=reply.status,
            tools_called=[call.model_dump(mode="json") for call in reply.tools_called],
            output_guardrail_passed=audit.output_guardrail_passed,
            output_guardrail_issues=list(audit.output_guardrail_issues),
            answer_markdown=reply.answer_markdown,
            latency_ms=reply.latency_ms,
            reviewer_id=owner_id,
        )
        record_chat(session, owner_id, reply)
        return reply

    with _idempotency_lock():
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
        try:
            outcome = save_feedback(
                session, message_id, reviewer.id, body.rating, body.comment
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail={"code": "INVALID_RATING"}
            ) from exc
        if outcome == "not_found":
            raise HTTPException(
                status_code=404, detail={"code": "CHAT_MESSAGE_NOT_FOUND"}
            )
        if outcome == "forbidden":
            raise HTTPException(
                status_code=403, detail={"code": "CHAT_MESSAGE_FORBIDDEN"}
            )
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

    with _idempotency_lock():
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
