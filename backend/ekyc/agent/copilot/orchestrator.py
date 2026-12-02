"""Orchestrate one guarded copilot turn using injected tool callables."""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from time import perf_counter
from typing import Any, Literal
from uuid import uuid4

from pydantic import ValidationError

from ekyc.agent.copilot.evidence import collect_facts, contains_pii
from ekyc.agent.copilot.guardrails import (
    OutputIssue,
    evidence_lines,
    input_guardrail,
    is_greeting_or_help,
    output_guardrail,
)
from ekyc.agent.copilot.presentation import CopilotSummary, present
from ekyc.agent.copilot.router import (
    LEGAL_REF,
    ConversationMemory,
    RoutingCatalog,
    ToolCall,
    find_glossary_term,
    plan_legal_tool,
    plan_tools,
    prepare_query,
    select_tool,
)
from ekyc.agent.llm import LLMClient, LLMUnavailable
from ekyc.contracts.chatbot import TOOL_MODELS, CalendarMode, ToolResponse
from ekyc.contracts.chatbot_api import (
    ChatDataScope,
    ChatFollowup,
    ChatRequest,
    ChatResponse,
    ChatToolCall,
    validate_tool_output,
)

ToolRegistry = Mapping[str, Callable[..., dict[str, Any]]]
_MAX_CALLS = 6
_GREETING_ANSWER = (
    "Xin chào! Tôi là **Trợ lý AML**, chỉ đọc dữ liệu và trả lời theo số liệu của hệ thống.\n\n"
    "Tôi có thể giúp anh/chị:\n"
    "- **Cảnh báo AML:** tóm tắt theo ngày, xu hướng, quy chuẩn kích hoạt nhiều nhất, phân bổ theo kênh và tiền tệ.\n"
    "- **Mô hình và mạng lưới:** độ trôi mô hình (PSI) và các cụm cảnh báo đang mở.\n"
    "- **Quy chuẩn và pháp lý:** giải thích quy chuẩn (`RAPID_FAN_OUT`, `PASS_THROUGH`, `BURST_OUT`...), "
    "nguyên văn văn bản pháp luật PCRT và thuật ngữ AML.\n\n"
    'Anh/chị có thể thử hỏi: *"Liệt kê danh mục quy chuẩn AML"*, *"Smurfing là gì?"*, '
    'hoặc *"Điều 25 Luật PCRT quy định gì?"*.'
)


@dataclass(frozen=True)
class TurnAudit:
    guardrail_allowed: bool
    guardrail_category: str
    output_guardrail_passed: bool
    output_guardrail_issues: list[OutputIssue]


def _dispatch(call: ToolCall, tools: ToolRegistry) -> ToolResponse:
    try:
        param_model, _ = TOOL_MODELS[call.name]
        arguments = param_model.model_validate(call.arguments)
        result = tools[call.name](
            **arguments.model_dump(mode="json", exclude_none=True)
        )
        return validate_tool_output(call.name, result)
    except ValidationError, KeyError, ValueError, TypeError:
        return ToolResponse.model_validate(
            {
                "status": "error",
                "data": {"error": "TOOL_UNAVAILABLE"},
                "meta": {"source": "copilot", "latency_ms": 0},
            }
        )


def _args_summary(
    call: ToolCall, result: ToolResponse, catalog: RoutingCatalog
) -> str | None:
    """Summarize closed/validated tool arguments without echoing free-text reviewer input."""
    args = call.arguments
    parts: list[str] = []
    start = args.get("start_date")
    end = args.get("end_date")
    if isinstance(start, str) and isinstance(end, str):
        cal = args.get("calendar_mode")
        window = start if start == end else f"{start}..{end}"
        parts.append(f"{window} ({cal})" if isinstance(cal, str) else window)
    for key in (
        "group_by",
        "breakdown_by",
        "review_status",
        "payment_format",
        "currency",
        "category",
    ):
        val = args.get(key)
        if isinstance(val, str) and val and val != "all" and not contains_pii(val):
            parts.append(f"{key}={val}")
    if isinstance(args.get("top_k"), int):
        parts.append(f"top={args['top_k']}")
    rule_id = args.get("rule_id")
    if isinstance(rule_id, str):
        parts.append(
            f"rule={rule_id}" if rule_id in catalog.rule_ids else "rule=unknown"
        )
    ref = args.get("ref")
    if isinstance(ref, str) and LEGAL_REF.fullmatch(ref):
        parts.append(f"ref={ref}")
    if call.name == "lookup_banking_term":
        if result.status == "ok" and isinstance(result.data.get("term_id"), str):
            parts.append(f"term={result.data['term_id']}")
        elif isinstance(args.get("term"), str):
            term = args["term"]
            if term in catalog.glossary_aliases and not contains_pii(term):
                parts.append(f"term={term}")
    if call.name == "search_legal_articles":
        doc_id = args.get("doc_id")
        valid_docs = {d.doc_id for d in catalog.legal_documents}
        if isinstance(doc_id, str) and doc_id in valid_docs:
            parts.append(f"doc={doc_id}")
    return " · ".join(parts) if parts else None


def _build_scope(
    results: list[tuple[ToolCall, ToolResponse]],
) -> ChatDataScope | None:
    if not results:
        return None
    run_id: str | None = None
    calendar_mode: CalendarMode | None = None
    start_date: str | None = None
    end_date: str | None = None
    avail_start: str | None = None
    avail_end: str | None = None
    fx_version: str | None = None
    usd_basis = None
    is_mock = False

    for call, res in results:
        meta = res.meta
        if meta.source.startswith("mock:"):
            is_mock = True
        if run_id is None and meta.run_id:
            run_id = meta.run_id
        if calendar_mode is None and meta.calendar_mode:
            calendar_mode = meta.calendar_mode
        if avail_start is None and meta.available_date_range:
            avail_start = meta.available_date_range.start_date.isoformat()
            avail_end = meta.available_date_range.end_date.isoformat()
        if fx_version is None and meta.fx_version:
            fx_version = meta.fx_version
        if usd_basis is None and meta.usd_basis:
            usd_basis = meta.usd_basis
        if start_date is None and isinstance(call.arguments.get("start_date"), str):
            start_date = call.arguments["start_date"]
        if end_date is None and isinstance(call.arguments.get("end_date"), str):
            end_date = call.arguments["end_date"]

    if not any((run_id, calendar_mode, start_date, avail_start, fx_version, is_mock)):
        return None
    return ChatDataScope(
        run_id=run_id,
        calendar_mode=calendar_mode,
        start_date=start_date,
        end_date=end_date,
        available_start_date=avail_start,
        available_end_date=avail_end,
        fx_version=fx_version,
        usd_basis=usd_basis,
        is_mock=is_mock,
    )


def _spike_date(result: ToolResponse, arguments: dict[str, Any]) -> str | None:
    changes: list[tuple[float, str]] = []
    for point in result.data.get("series", []):
        delta = point.get("alert_count_delta_pct_vs_prev_day")
        if delta is None:
            delta = point.get("alerts_touching_delta_pct_vs_prev_day")
        if (
            delta is not None
            and delta > 0
            and arguments["start_date"] <= point["date"] <= arguments["end_date"]
        ):
            changes.append((delta, point["date"]))
    return max(changes)[1] if changes else None


def converse(
    request: ChatRequest,
    *,
    llm: LLMClient,
    tools: ToolRegistry,
    last_days: Mapping[CalendarMode, date],
    memory: ConversationMemory | None = None,
    catalog: RoutingCatalog,
    first_file_day: date | None = None,
) -> tuple[ChatResponse, ConversationMemory, TurnAudit]:
    started = perf_counter()
    previous = memory or ConversationMemory()
    invalid_date = False
    try:
        text, calendar, dates = prepare_query(
            request.query, last_days, previous, catalog, first_file_day
        )
    except ValueError:
        invalid_date = True
        text, calendar, dates = request.query, "business", []
    # Historical file dates can be outside the dataset. The tool reports empty.
    cutoff = max(last_days.values()) if calendar == "file" else last_days["business"]
    known_term = bool(find_glossary_term(text, catalog))
    legal_call = plan_legal_tool(
        text, catalog, previous.legal_ref, original_query=request.query
    )
    guard = input_guardrail(
        request.query,
        last_day=cutoff,
        known_term=known_term,
        legal_lookup=legal_call is not None,
    )
    if guard["category"] == "BLOCKED_OFF_TOPIC":
        guard = input_guardrail(
            text,
            last_day=cutoff,
            known_term=known_term,
            legal_lookup=legal_call is not None,
            llm=llm,
        )
    elif guard["allowed"]:
        guard = input_guardrail(
            text,
            last_day=cutoff,
            known_term=known_term,
            legal_lookup=legal_call is not None,
            llm=llm,
        )

    message_id = str(uuid4())
    if invalid_date or not guard["allowed"] or any(day > cutoff for day in dates):
        return (
            ChatResponse(
                message_id=message_id,
                status="refused",
                answer_markdown=guard["refusal_message"]
                or (
                    "Ngày trong câu hỏi không hợp lệ."
                    if invalid_date
                    else "Khoảng ngày vượt quá dữ liệu replay hiện có."
                ),
                blocks=[],
                scope=None,
                followups=[],
                citations=[],
                tools_called=[],
                latency_ms=int((perf_counter() - started) * 1000),
            ),
            previous,
            TurnAudit(guard["allowed"], guard["category"], False, []),
        )

    if not invalid_date and guard["allowed"] and is_greeting_or_help(request.query):
        return (
            ChatResponse(
                message_id=message_id,
                status="ok",
                answer_markdown=_GREETING_ANSWER,
                blocks=[],
                scope=None,
                followups=[],
                citations=[],
                tools_called=[],
                latency_ms=int((perf_counter() - started) * 1000),
            ),
            previous,
            TurnAudit(guard["allowed"], guard["category"], True, []),
        )

    plan = plan_tools(
        text,
        guard["category"],
        calendar,
        dates,
        last_days[calendar],
        catalog,
        original_query=request.query,
        legal_call=legal_call,
    )
    outputs: list[dict[str, object]] = []
    executed: list[tuple[ToolCall, ToolResponse]] = []
    sources: list[str] = []
    calls: list[ChatToolCall] = []
    active_rule = previous.rule_id
    active_legal_ref = previous.legal_ref
    legal_suggestion: str | None = None
    while plan.calls and len(calls) < _MAX_CALLS:
        call = select_tool(llm, guard["category"], plan.calls, catalog)
        result = _dispatch(call, tools)
        executed.append((call, result))
        outputs.append(
            {"tool_name": call.name, "result": result.model_dump(mode="json")}
        )
        sources.append(result.meta.source)
        calls.append(
            ChatToolCall(
                name=call.name,
                status=result.status,
                latency_ms=result.meta.latency_ms,
                args_summary=_args_summary(call, result, catalog),
            )
        )
        if call.name == "lookup_banking_term" and result.status == "not_found":
            if result.data.get("suggested_tool") == "get_aml_rule_detail":
                plan.calls.extend(
                    ToolCall("get_aml_rule_detail", {"rule_id": code})
                    for code in (result.data.get("suggested_rule_ids") or [])
                    if code in catalog.rule_ids
                )
            term_ids = result.data.get("suggested_term_ids") or []
            plan.calls.extend(
                ToolCall("lookup_banking_term", {"term": catalog.term_names[term_id]})
                for term_id in term_ids
                if term_id in catalog.term_names
            )
        if result.status == "not_found" and call.name in {
            "get_legal_article",
            "search_legal_articles",
        }:
            legal_suggestion = next(
                (
                    ref
                    for ref in (result.data.get("suggested_refs") or [])
                    if isinstance(ref, str) and LEGAL_REF.fullmatch(ref)
                ),
                None,
            )
        if result.status != "ok":
            continue
        if call.name == "get_legal_article":
            active_legal_ref = result.data["ref"]
        if call.name == "lookup_banking_term" and plan.include_legal_sources:
            refs = dict.fromkeys(
                row["article_ref"]
                for row in result.data["legal_refs"]
                if row.get("article_ref") and LEGAL_REF.fullmatch(row["article_ref"])
            )
            plan.calls.extend(
                ToolCall("get_legal_article", {"ref": ref}) for ref in refs
            )
        if call.name == "get_aml_trends" and plan.rank_spike_day:
            spike_day = _spike_date(result, call.arguments)
            if spike_day:
                plan.calls.append(
                    ToolCall(
                        "get_top_flagged_rules",
                        {
                            "start_date": spike_day,
                            "end_date": spike_day,
                            "calendar_mode": calendar,
                            **plan.ranking_filters,
                        },
                    )
                )
        elif call.name == "get_top_flagged_rules":
            ranking = result.data.get("velocity_rules_ranking", [])
            code = ranking[0].get("rule_id") if ranking else None
            if code in catalog.rule_ids:
                active_rule = code
                if plan.explain_top_rule:
                    plan.calls.append(
                        ToolCall("get_aml_rule_detail", {"rule_id": code})
                    )
        elif call.name == "get_aml_rule_detail":
            code = result.data.get("rule_id")
            if code in catalog.rule_ids and code == call.arguments["rule_id"]:
                active_rule = code

    lines = evidence_lines(outputs)
    draft, blocks, citations, followups = present(
        lines,
        calls,
        sources,
        official_urls={doc.doc_id: doc.url for doc in catalog.legal_documents},
        verbatim={
            path: fact.verbatim
            for path, fact in collect_facts(outputs).items()
            if fact.verbatim is not None
        },
        prefer_network=bool(
            re.search(r"\b(?:cum|mang luoi|clusters?|network)\b", text)
        ),
    )
    checked = output_guardrail(draft, outputs, natural=True)
    rejected_issues: list[OutputIssue] = []
    if lines and not any(c.source_type == "legal_document" for c in citations):
        try:
            generated = llm.structured(
                prompt_id="copilot_summary/v1",
                data={"evidence_lines": lines[:120]},
                schema=CopilotSummary,
            )
            candidate = output_guardrail(generated.summary, outputs, natural=True)
            if candidate["passed"]:
                checked = candidate
            else:
                rejected_issues = candidate["issues"]
        except LLMUnavailable:
            pass
    status: Literal["ok", "empty", "error"] = "ok" if checked["passed"] else "empty"
    if not checked["passed"] and (
        lines or any(call.status == "error" for call in calls)
    ):
        status = "error"
    if not checked["passed"]:
        blocks, citations, followups = [], [], []
        if status == "empty" and legal_suggestion:
            followups = [
                ChatFollowup(label=f"Tra {legal_suggestion}", query=legal_suggestion)
            ]

    if checked["passed"]:
        if any(
            call.status == "ok"
            and call.name.startswith("get_")
            and call.name not in {"get_aml_rule_detail", "get_legal_article"}
            for call in calls
        ):
            previous = plan.context
        previous = previous.model_copy(
            update={"rule_id": active_rule, "legal_ref": active_legal_ref}
        )
    return (
        ChatResponse(
            message_id=message_id,
            status=status,
            answer_markdown=(
                f"Bạn có muốn tra điều khoản `{legal_suggestion}` không?"
                if status == "empty" and legal_suggestion
                else checked["final_answer"]
            ),
            blocks=blocks,
            scope=_build_scope(executed),
            followups=followups,
            citations=citations,
            tools_called=calls,
            latency_ms=int((perf_counter() - started) * 1000),
        ),
        previous,
        TurnAudit(
            guard["allowed"],
            guard["category"],
            checked["passed"],
            [*rejected_issues, *checked["issues"]],
        ),
    )
