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
    output_guardrail,
)
from ekyc.agent.copilot.presentation import present
from ekyc.agent.copilot.router import (
    RULE_IDS,
    ConversationMemory,
    ToolCall,
    plan_tools,
    prepare_query,
    select_tool,
)
from ekyc.agent.llm import LLMClient
from ekyc.contracts.chatbot import TOOL_MODELS, CalendarMode, ToolResponse
from ekyc.contracts.chatbot_api import (
    ChatRequest,
    ChatResponse,
    ChatToolCall,
    validate_tool_output,
)

ToolRegistry = Mapping[str, Callable[..., dict[str, Any]]]
_MAX_CALLS = 6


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
) -> tuple[ChatResponse, ConversationMemory]:
    started = perf_counter()
    previous = memory or ConversationMemory()
    invalid_date = False
    try:
        text, calendar, dates = prepare_query(request.query, last_days, previous)
    except ValueError:
        invalid_date = True
        text, calendar, dates = request.query, "business", []
    # Historical file dates can be outside the dataset. The tool reports empty.
    cutoff = last_days["business"]
    guard = input_guardrail(request.query, last_day=cutoff)
    if guard["category"] == "BLOCKED_OFF_TOPIC":
        guard = input_guardrail(text, last_day=cutoff)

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

    plan = plan_tools(text, guard["category"], calendar, dates, last_days[calendar])
    outputs: list[dict[str, object]] = []
    sources: list[str] = []
    calls: list[ChatToolCall] = []
    active_rule = previous.rule_id
    while plan.calls and len(calls) < _MAX_CALLS:
        call = select_tool(llm, guard["category"], plan.calls)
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
                        },
                    )
                )
        elif call.name == "get_top_flagged_rules":
            ranking = result.data.get("velocity_rules_ranking", [])
            code = ranking[0].get("rule_id") if ranking else None
            if code in RULE_IDS:
                active_rule = code
                if plan.explain_top_rule:
                    plan.calls.append(
                        ToolCall("get_aml_rule_detail", {"rule_id": code})
                    )
        elif call.name == "get_aml_rule_detail":
            code = result.data.get("rule_id")
            if code in RULE_IDS and code == call.arguments["rule_id"]:
                active_rule = code

    lines = evidence_lines(outputs)
    draft, table, citations = present(lines, calls, sources)
    checked = output_guardrail(draft, outputs)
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
