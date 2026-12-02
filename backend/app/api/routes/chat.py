"""Reviewer copilot chat and feedback.

A chat turn runs in three steps (architecture system rule 3, as `app/onboarding.py` runs a
check): read the conversation and the replay's days and end that read; run the turn, its LLM
and tool calls holding no lock and no transaction (each tool opens its own short session);
then record it through `once()` (D-039) in one short transaction: the conversation's next
context, the turn row and the `copilot.chat` audit event. A retry of a finished call answers
from its record (`replayed`) without running the turn again. A turn that another turn of the
same conversation overtook saves nothing and answers 409 `CONVERSATION_BUSY`; the client sends
it again under a new key.
"""

from datetime import UTC, date, datetime
from functools import cache
from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlmodel import Session

from app.api.deps import ReviewerUser, SessionDep
from app.api.idempotency import IdempotencyKey, once, replayed, request_hash
from app.chatbot._common import snapshot_from_session
from app.chatbot.memory import advance_conversation, read_conversation
from app.chatbot.registry import build_tool_registry
from app.chatbot.tools_knowledge import get_aml_rule_detail, glossary, list_aml_rules
from app.chatbot.tools_legal import corpus_library
from app.chatbot.turns import save_feedback, save_turn
from app.core.db import engine
from app.llm import configured_llm
from app.stores.audit import SqlAuditLog
from app.traces import record_trace
from ekyc.agent.copilot.router import LegalSource, RoutingCatalog
from ekyc.contracts.chatbot import CalendarMode, RuleDetail
from ekyc.contracts.chatbot_api import (
    AmlRules,
    ChatFeedbackRequest,
    ChatFeedbackResponse,
    ChatRequest,
    ChatResponse,
    CopilotContext,
)
from ekyc.risk.aml.fx import load_fx
from ekyc.service.copilot import run_chat
from ekyc.trace import trace_scope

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
    """The current run's last played day in each calendar and its first file day. With no
    run played yet, today in both: every date the reviewer may ask about has no data."""
    clock = snapshot_from_session(session)
    if clock is not None and clock.last_day is not None:
        return (
            {
                "file": clock.last_day,
                "business": clock.shown(clock.last_day, "business"),
            },
            next(iter(clock.replay_days), None),
        )
    today = datetime.now(UTC).date()
    return {"business": today, "file": today}, None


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


class _Overtaken(Exception):
    """Another turn of the same conversation saved after this one read it."""


def _open_session() -> Session:
    return Session(engine)


@router.post("/chat")
def chat(
    session: SessionDep, reviewer: ReviewerUser, body: ChatRequest, key: IdempotencyKey
) -> ChatResponse:
    owner_id = reviewer.id
    scope, request = "copilot.chat", request_hash(body.session_id, body.query)
    stored = replayed(session, owner_id=owner_id, scope=scope, key=key, request=request)
    if stored is not None:
        return cast(ChatResponse, stored)

    context, read_turns = read_conversation(session, owner_id, body.session_id)
    last_days, first_file_day = _replay_dates(session)
    session.rollback()  # end the read: the turn below holds no transaction
    with (
        trace_scope() as trace_id,
        record_trace("copilot.chat", user_id=owner_id) as trace,
        configured_llm() as llm,
    ):
        reply, next_context, audit = run_chat(
            body,
            llm=llm,
            tools=build_tool_registry(_open_session),
            last_days=last_days,
            first_file_day=first_file_day,
            context=context,
            catalog=routing_catalog(),
        )
        trace.note(outcome=reply.status)

    def work() -> ChatResponse:
        if not advance_conversation(
            session,
            owner_id,
            body.session_id,
            read_turns=read_turns,
            context=next_context,
        ):
            raise _Overtaken
        save_turn(
            session,
            message_id=reply.message_id,
            session_id=body.session_id,
            guardrail_allowed=audit.guardrail_allowed,
            guardrail_category=audit.guardrail_category,
            response_status=reply.status,
            tools_called=[call.model_dump(mode="json") for call in reply.tools_called],
            output_guardrail_passed=audit.output_guardrail_passed,
            output_guardrail_issues=list(audit.output_guardrail_issues),
            answer_markdown=reply.answer_markdown,
            latency_ms=reply.latency_ms,
            reviewer_id=owner_id,
            trace_id=trace_id,
        )
        record_chat(session, owner_id, reply)
        return reply

    try:
        answer: Any = once(
            session,
            owner_id=owner_id,
            scope=scope,
            key=key,
            request=request,
            work=work,
        )
    except _Overtaken as exc:
        raise HTTPException(
            status_code=409, detail={"code": "CONVERSATION_BUSY"}
        ) from exc
    return cast(ChatResponse, answer)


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


@router.get("/aml-rules")
def aml_rules(_: ReviewerUser) -> AmlRules:
    """Every rule code as the copilot explains it; a rule citation links to its section."""
    return AmlRules(
        rules=[
            RuleDetail.model_validate(get_aml_rule_detail(row["rule_id"])["data"])
            for row in list_aml_rules()["data"]["rules"]
        ]
    )


@router.get("/copilot/context")
def copilot_context(session: SessionDep, _: ReviewerUser) -> CopilotContext:
    """Loaded replay window and catalog counts for the reviewer copilot."""
    catalog = routing_catalog()
    clock = snapshot_from_session(session)
    file_range = clock.available_date_range("file") if clock is not None else None
    biz_range = clock.available_date_range("business") if clock is not None else None
    return CopilotContext(
        has_data=file_range is not None,
        run_id=clock.run_id if clock is not None and file_range is not None else None,
        business_start=biz_range.start_date.isoformat() if biz_range else None,
        business_end=biz_range.end_date.isoformat() if biz_range else None,
        file_start=file_range.start_date.isoformat() if file_range else None,
        file_end=file_range.end_date.isoformat() if file_range else None,
        rule_count=len(catalog.rule_ids),
        legal_doc_count=len(catalog.legal_documents),
    )
