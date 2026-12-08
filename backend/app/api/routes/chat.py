"""Reviewer assistant chat and feedback.

A chat turn runs in three steps (architecture system rule 3, as `app/onboarding.py` runs a
check): read the conversation and the replay's days and end that read; run the turn, its LLM
and tool calls holding no lock and no transaction (each tool opens its own short session);
then record it through `once()` (D-039) in one short transaction: the conversation's next
context (and its title, after its first storable question), the turn row and the
`assistant.chat` audit event. A retry of a finished call answers
from its record (`replayed`) without running the turn again. A turn that another turn of the
same conversation overtook saves nothing and answers 409 `CONVERSATION_BUSY`; the client sends
it again under a new key.

`/assistant/conversations` lists, reads, renames and deletes the reviewer's own stored
conversations (`app/chatbot/conversations.py`); another reviewer's id is 404.
"""

from collections import defaultdict
from datetime import UTC, date, datetime
from functools import cache
from typing import Annotated, Any, cast
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path
from sqlmodel import Session

from app.api.deps import ReviewerUser, SessionDep
from app.api.idempotency import IdempotencyKey, once, replayed, request_hash
from app.chatbot._common import snapshot_from_session
from app.chatbot.conversations import (
    delete_conversation,
    list_conversations,
    read_conversation_turns,
    rename_conversation,
)
from app.chatbot.legal_corpus import load_corpus
from app.chatbot.memory import advance_conversation, read_conversation
from app.chatbot.registry import build_tool_registry
from app.chatbot.rule_texts import RULE_LEGAL_REFS
from app.chatbot.tools_knowledge import get_aml_rule_detail, glossary, list_aml_rules
from app.chatbot.tools_legal import get_legal_tree
from app.chatbot.turns import save_feedback, save_turn, stored_question
from app.core.db import engine
from app.llm import configured_llm
from app.stores.audit import SqlAuditLog
from app.traces import record_trace
from ekyc.agent.assistant.catalog import AssistantCatalog, LegalSource
from ekyc.agent.guardrails.pii import contains_pii
from ekyc.contracts.chatbot import (
    CalendarMode,
    LawBacklink,
    LegalDocumentTree,
    RuleDetail,
)
from ekyc.contracts.chatbot_api import (
    AmlRules,
    AssistantContext,
    ChatFeedbackRequest,
    ChatFeedbackResponse,
    ChatRequest,
    ChatResponse,
    Conversation,
    ConversationDeleted,
    ConversationList,
    ConversationRename,
    ConversationSummary,
)
from ekyc.service.assistant import conversation_title, run_chat
from ekyc.trace import trace_scope

router = APIRouter(tags=["assistant"])


@cache
def assistant_catalog() -> AssistantCatalog:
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
    return AssistantCatalog(
        rule_ids=tuple(row["rule_id"] for row in list_aml_rules()["data"]["rules"]),
        glossary_aliases=tuple(
            sorted(
                glossary_names,
                key=lambda alias: (-len(alias), alias),
            )
        ),
        glossary_names=glossary_names,
        legal_documents=tuple(
            LegalSource(
                doc.doc_id,
                doc.url,
                (
                    doc.doc_id,
                    doc.url,
                    doc.doc_number,
                    doc.title,
                    *short_names.get(doc.doc_id, ()),
                ),
            )
            for doc in load_corpus().documents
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
        event_type="assistant.chat",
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


@cache
def _law_backlinks() -> dict[str, list[LawBacklink]]:
    index: dict[str, list[LawBacklink]] = defaultdict(list)
    for rule in list_aml_rules()["data"]["rules"]:
        code = rule["rule_id"]
        for ref in RULE_LEGAL_REFS.get(code, ()):
            index[ref].append(LawBacklink(kind="rule", id=code, label=rule["name_vi"]))
    for term in glossary():
        for citation in term.legal_refs:
            index[citation.ref].append(
                LawBacklink(kind="glossary", id=term.term_id, label=term.term_vi)
            )
    return dict(index)


@router.get("/laws/{doc_id}")
def read_law(doc_id: str, _reviewer: ReviewerUser) -> LegalDocumentTree:
    tree = get_legal_tree(doc_id)
    if tree is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy văn bản pháp luật.")
    backlinks = _law_backlinks()
    return LegalDocumentTree(
        document=tree.document,
        nodes=tree.nodes,
        cited_by={
            node.ref: backlinks[node.ref]
            for node in tree.nodes
            if node.ref in backlinks
        },
    )


@router.post("/chat")
def chat(
    session: SessionDep, reviewer: ReviewerUser, body: ChatRequest, key: IdempotencyKey
) -> ChatResponse:
    owner_id = reviewer.id
    scope, request = "assistant.chat", request_hash(body.session_id, body.query)
    stored = replayed(session, owner_id=owner_id, scope=scope, key=key, request=request)
    if stored is not None:
        return cast(ChatResponse, stored)

    context, read_turns, titled = read_conversation(session, owner_id, body.session_id)
    last_days, first_file_day = _replay_dates(session)
    session.rollback()  # end the read: the turn below holds no transaction
    with (
        trace_scope() as trace_id,
        record_trace(
            "assistant.chat", subject_id=body.session_id, user_id=owner_id
        ) as trace,
        configured_llm() as llm,
    ):
        reply, next_context, audit = run_chat(
            body,
            llm=llm,
            tools=build_tool_registry(_open_session),
            last_days=last_days,
            first_file_day=first_file_day,
            context=context,
            catalog=assistant_catalog(),
        )
        trace.note(outcome=reply.status, stop_reason=audit.stop_reason)
        _, question_hidden = stored_question(body.query, audit.stop_reason)
        title = (
            conversation_title(body.query, llm=llm)
            if not titled and not question_hidden and reply.status != "error"
            else None
        )

    def work() -> ChatResponse:
        if not advance_conversation(
            session,
            owner_id,
            body.session_id,
            read_turns=read_turns,
            context=next_context,
            title=title,
        ):
            raise _Overtaken
        save_turn(
            session,
            message_id=reply.message_id,
            session_id=body.session_id,
            guardrail_allowed=audit.guardrail_allowed,
            guardrail_category=audit.guardrail_category,
            response_status=reply.status,
            stop_reason=audit.stop_reason,
            tools_called=[call.model_dump(mode="json") for call in reply.tools_called],
            output_guardrail_passed=audit.output_guardrail_passed,
            output_guardrail_issues=list(audit.output_guardrail_issues),
            question=body.query,
            answer_markdown=reply.answer_markdown,
            blocks=[block.model_dump(mode="json") for block in reply.blocks],
            citations=[c.model_dump(mode="json") for c in reply.citations],
            followups=[f.model_dump(mode="json") for f in reply.followups],
            scope=reply.scope.model_dump(mode="json") if reply.scope else None,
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
            event_type="assistant.feedback",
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
            scope="assistant.feedback",
            key=key,
            request=request_hash(body.model_dump_json()),
            work=work,
        ),
    )


@router.get("/aml-rules")
def aml_rules(_: ReviewerUser) -> AmlRules:
    """Every rule code as the assistant explains it; a rule citation links to its section."""
    return AmlRules(
        rules=[
            RuleDetail.model_validate(get_aml_rule_detail(row["rule_id"])["data"])
            for row in list_aml_rules()["data"]["rules"]
        ]
    )


@router.get("/assistant/context")
def assistant_context(session: SessionDep, _: ReviewerUser) -> AssistantContext:
    """Loaded replay window and catalog counts for the reviewer assistant."""
    catalog = assistant_catalog()
    clock = snapshot_from_session(session)
    biz_range = clock.available_date_range("business") if clock is not None else None
    return AssistantContext(
        has_data=biz_range is not None,
        run_id=clock.run_id if clock is not None and biz_range is not None else None,
        business_start=biz_range.start_date.isoformat() if biz_range else None,
        business_end=biz_range.end_date.isoformat() if biz_range else None,
        rule_count=len(catalog.rule_ids),
        legal_doc_count=len(catalog.legal_documents),
    )


ConversationId = Annotated[str, Path(min_length=1, max_length=64)]


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail={"code": "CONVERSATION_NOT_FOUND"})


@router.get("/assistant/conversations")
def conversations(session: SessionDep, reviewer: ReviewerUser) -> ConversationList:
    """The reviewer's own conversations, newest first."""
    return ConversationList(conversations=list_conversations(session, reviewer.id))


@router.get("/assistant/conversations/{conversation_id}")
def conversation(
    session: SessionDep, reviewer: ReviewerUser, conversation_id: ConversationId
) -> Conversation:
    """One of the reviewer's conversations with its turns in order."""
    found = read_conversation_turns(session, reviewer.id, conversation_id)
    if found is None:
        raise _not_found()
    return found


@router.patch("/assistant/conversations/{conversation_id}")
def rename(
    session: SessionDep,
    reviewer: ReviewerUser,
    conversation_id: ConversationId,
    body: ConversationRename,
    key: IdempotencyKey,
) -> ConversationSummary:
    def work() -> ConversationSummary:
        title = " ".join(body.title.split())
        if not title or contains_pii(title):
            raise HTTPException(status_code=422, detail={"code": "INVALID_TITLE"})
        renamed = rename_conversation(session, reviewer.id, conversation_id, title)
        if renamed is None:
            raise _not_found()
        SqlAuditLog(session).append(
            actor=f"user:{reviewer.id}",
            event_type="assistant.conversation_renamed",
            payload={"conversation_id": conversation_id},
        )
        return renamed

    return cast(
        ConversationSummary,
        once(
            session,
            owner_id=reviewer.id,
            scope="assistant.rename",
            key=key,
            request=request_hash(conversation_id, body.title),
            work=work,
        ),
    )


@router.delete("/assistant/conversations/{conversation_id}")
def delete(
    session: SessionDep,
    reviewer: ReviewerUser,
    conversation_id: ConversationId,
    key: IdempotencyKey,
) -> ConversationDeleted:
    def work() -> ConversationDeleted:
        if not delete_conversation(session, reviewer.id, conversation_id):
            raise _not_found()
        SqlAuditLog(session).append(
            actor=f"user:{reviewer.id}",
            event_type="assistant.conversation_deleted",
            payload={"conversation_id": conversation_id},
        )
        return ConversationDeleted(id=conversation_id)

    return cast(
        ConversationDeleted,
        once(
            session,
            owner_id=reviewer.id,
            scope="assistant.delete",
            key=key,
            request=request_hash(conversation_id),
            work=work,
        ),
    )
