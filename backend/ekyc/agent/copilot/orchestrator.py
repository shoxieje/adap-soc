"""Orchestrate one guarded copilot turn using injected tool callables."""

from collections.abc import Callable, Mapping
from datetime import date
from time import perf_counter
from typing import Any, Literal
from uuid import uuid4

from pydantic import ValidationError

from ekyc.agent.copilot.guardrails import (
    evidence_lines,
    input_guardrail,
    is_greeting_or_help,
    output_guardrail,
)
from ekyc.agent.copilot.presentation import CopilotSummary, present
from ekyc.agent.copilot.router import (
    ConversationMemory,
    RoutingCatalog,
    ToolCall,
    find_glossary_term,
    plan_tools,
    prepare_query,
    select_tool,
)
from ekyc.agent.llm import LLMClient, LLMUnavailable
from ekyc.contracts.chatbot import TOOL_MODELS, CalendarMode, ToolResponse
from ekyc.contracts.chatbot_api import (
    ChatRequest,
    ChatResponse,
    ChatToolCall,
    validate_tool_output,
)

ToolRegistry = Mapping[str, Callable[..., dict[str, Any]]]
_MAX_CALLS = 6
_GREETING_ANSWER = (
    "Xin chào! Tôi là **AML Reviewer Copilot**, trợ lý hỗ trợ thẩm định AML và tra cứu nghiệp vụ ngân hàng.\n\n"
    "Tôi có thể giúp anh/chị:\n"
    "- **Thống kê & xu hướng cảnh báo AML:** tóm tắt cảnh báo theo ngày, biến động xu hướng, top quy chuẩn kích hoạt, phân bổ theo kênh thanh toán và tiền tệ.\n"
    "- **Giám sát mô hình & mạng lưới:** kiểm tra trôi mô hình (PSI) và các cụm mạng lưới cảnh báo đang mở.\n"
    "- **Quy chuẩn & pháp lý PCRT:** giải thích các luật tốc độ (`RAPID_FAN_OUT`, `PASS_THROUGH`, `BURST_OUT`...), quy trình thẩm định (D-008: Lock/Watch/Dismiss) và thuật ngữ AML.\n"
    "- **Tra cứu kiến thức ngân hàng:** giải đáp các nghiệp vụ ngân hàng phổ biến (nạp/chuyển tiền, mở tài khoản, Napas/SWIFT/eKYC...) và tự động tra cứu nguồn Internet công khai khi kho nội bộ chưa có.\n\n"
    'Anh/chị có thể thử hỏi: *"Liệt kê danh mục quy chuẩn AML"*, *"Smurfing là gì?"*, hoặc *"Cách nạp tiền và chuyển tiền liên ngân hàng"*.'
)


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
) -> tuple[ChatResponse, ConversationMemory]:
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
    guard = input_guardrail(request.query, last_day=cutoff, known_term=known_term)
    if guard["category"] == "BLOCKED_OFF_TOPIC":
        guard = input_guardrail(text, last_day=cutoff, known_term=known_term, llm=llm)
    elif guard["allowed"]:
        guard = input_guardrail(text, last_day=cutoff, known_term=known_term, llm=llm)

    message_id = str(uuid4())
    if invalid_date or not guard["allowed"] or any(day > cutoff for day in dates):
        return ChatResponse(
            message_id=message_id,
            status="refused",
            answer_markdown=guard["refusal_message"]
            or (
                "Ngày trong câu hỏi không hợp lệ."
                if invalid_date
                else "Khoảng ngày vượt quá dữ liệu replay hiện có."
            ),
            structured_table=None,
            citations=[],
            tools_called=[],
            latency_ms=int((perf_counter() - started) * 1000),
        ), previous

    if not invalid_date and guard["allowed"] and is_greeting_or_help(request.query):
        return ChatResponse(
            message_id=message_id,
            status="ok",
            answer_markdown=_GREETING_ANSWER,
            structured_table=None,
            citations=[],
            tools_called=[],
            latency_ms=int((perf_counter() - started) * 1000),
        ), previous

    plan = plan_tools(
        text,
        guard["category"],
        calendar,
        dates,
        last_days[calendar],
        catalog,
        raw_query=request.query.strip(),
    )
    outputs: list[dict[str, object]] = []
    sources: list[str] = []
    calls: list[ChatToolCall] = []
    active_rule = previous.rule_id
    while plan.calls and len(calls) < _MAX_CALLS:
        call = select_tool(llm, guard["category"], plan.calls, catalog)
        result = _dispatch(call, tools)
        outputs.append(
            {"tool_name": call.name, "result": result.model_dump(mode="json")}
        )
        sources.append(result.meta.source)
        calls.append(
            ChatToolCall(
                name=call.name, status=result.status, latency_ms=result.meta.latency_ms
            )
        )
        if call.name == "lookup_banking_term" and result.status == "not_found":
            queued_local = False
            if result.data.get("suggested_tool") == "get_aml_rule_detail":
                suggested_rules = [
                    ToolCall("get_aml_rule_detail", {"rule_id": code})
                    for code in (result.data.get("suggested_rule_ids") or [])
                    if code in catalog.rule_ids
                ]
                plan.calls.extend(suggested_rules)
                queued_local = queued_local or bool(suggested_rules)
            term_ids = result.data.get("suggested_term_ids") or []
            suggested_terms = [
                ToolCall("lookup_banking_term", {"term": catalog.term_names[term_id]})
                for term_id in term_ids
                if term_id in catalog.term_names
            ]
            plan.calls.extend(suggested_terms)
            queued_local = queued_local or bool(suggested_terms)
            web_query = request.query.strip()[:200]
            if (
                not queued_local
                and "search_banking_web" in tools
                and len(web_query) >= 2
                and not any(prev.name == "search_banking_web" for prev in calls)
                and not any(nxt.name == "search_banking_web" for nxt in plan.calls)
            ):
                plan.calls.append(ToolCall("search_banking_web", {"query": web_query}))
        if result.status != "ok":
            continue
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
    draft, table, citations = present(lines, calls, sources)
    checked = output_guardrail(draft, outputs, natural=True)
    if lines:
        try:
            generated = llm.structured(
                prompt_id="copilot_summary/v1",
                data={"evidence_lines": lines[:120]},
                schema=CopilotSummary,
            )
            candidate = output_guardrail(generated.summary, outputs, natural=True)
            if candidate["passed"]:
                checked = candidate
        except LLMUnavailable:
            pass
    status: Literal["ok", "empty", "error"] = "ok" if checked["passed"] else "empty"
    if not checked["passed"] and (
        lines or any(call.status == "error" for call in calls)
    ):
        status = "error"
    if not checked["passed"]:
        table, citations = None, []

    if checked["passed"]:
        if any(
            call.status == "ok"
            and call.name.startswith("get_")
            and call.name != "get_aml_rule_detail"
            for call in calls
        ):
            previous = plan.context
        previous = previous.model_copy(update={"rule_id": active_rule})
    return ChatResponse(
        message_id=message_id,
        status=status,
        answer_markdown=checked["final_answer"],
        structured_table=table,
        citations=citations,
        tools_called=calls,
        latency_ms=int((perf_counter() - started) * 1000),
    ), previous
