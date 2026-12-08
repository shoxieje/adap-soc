"""Model-driven tool-calling loop for the AML reviewer assistant."""

import inspect
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from functools import cache
from time import perf_counter
from typing import Any, Final, Literal
from uuid import uuid4

from pydantic import ValidationError

from ekyc.agent.assistant.catalog import AssistantCatalog
from ekyc.agent.assistant.dates import available_replay_dates, mentions_replay_period
from ekyc.agent.assistant.fallback import (
    fallback_refusal,
    is_english_query,
    plan_fallback,
    render_fallback_answer,
)
from ekyc.agent.assistant.guardrails import (
    REFUSAL_TEXTS,
    DeclineParams,
    DeclineReason,
    OutputIssue,
    check_input,
    check_output,
    retry_feedback,
)
from ekyc.agent.assistant.memory import ConversationMemory
from ekyc.agent.assistant.presentation import (
    ExecutedCall,
    build_presentation,
    build_scope,
    summarize_args,
)
from ekyc.agent.guardrails.numbers import display_value
from ekyc.agent.guardrails.pii import SENSITIVE_INPUT_FIELDS, find_pii
from ekyc.agent.llm import (
    LLMClient,
    LLMUnavailable,
    Message,
    ToolSpec,
    is_public_pdf_page,
)
from ekyc.contracts.chatbot import TOOL_MODELS, CalendarMode, ToolMeta, ToolResponse
from ekyc.contracts.chatbot_api import (
    ChatRequest,
    ChatResponse,
    ChatToolCall,
    StopReason,
    validate_tool_output,
)
from ekyc.observe import observe

SYSTEM_PROMPT_ID: Final = "assistant_system/v1"
DECLINE_TOOL_NAME: Final = "decline"
MAX_STEPS: Final = 6
MAX_TOOL_CALLS: Final = 6

ToolRegistry = Mapping[str, Callable[..., dict[str, Any]]]

_PII_VALUE_KINDS: Final[frozenset[str]] = frozenset(
    {"account_id", "email", "phone", "passport", "national_id", "image"}
)
_LLM_META_KEYS: Final[tuple[str, ...]] = (
    "calendar_mode",
    "available_date_range",
    "fx_version",
    "usd_basis",
    "note",
)


@dataclass(frozen=True)
class TurnAudit:
    guardrail_allowed: bool
    guardrail_category: str
    output_guardrail_passed: bool
    output_guardrail_issues: list[OutputIssue]
    stop_reason: StopReason = "answered"


@cache
def build_tool_specs() -> tuple[ToolSpec, ...]:
    """Tool specs derived from `TOOL_MODELS` params models plus the `decline` control tool."""
    specs: list[ToolSpec] = [
        ToolSpec(
            name=name,
            description=inspect.cleandoc(param_model.__doc__ or ""),
            parameters=param_model.model_json_schema(),
        )
        for name, (param_model, _) in TOOL_MODELS.items()
    ]
    specs.append(
        ToolSpec(
            name=DECLINE_TOOL_NAME,
            description=inspect.cleandoc(DeclineParams.__doc__ or ""),
            parameters=DeclineParams.model_json_schema(),
        )
    )
    return tuple(specs)


def _build_context_message(
    last_days: Mapping[CalendarMode, date],
    first_file_day: date | None,
    catalog: AssistantCatalog,
    *,
    english: bool,
) -> Message:
    """Typed replay and catalog context sent as a separate message, never in instructions."""
    file_last = last_days["file"]
    biz_last = last_days["business"]
    available = available_replay_dates(last_days, first_file_day)

    payload: dict[str, Any] = {
        "replay_context": {
            "has_data": first_file_day is not None,
            "today_business_date": biz_last.isoformat(),
            "today_file_date": file_last.isoformat(),
            "available_business_dates": available.get("business"),
            "available_file_dates": available.get("file"),
            "default_calendar_mode": "business",
            "rule_count": len(catalog.rule_ids),
            "legal_document_ids": [doc.doc_id for doc in catalog.legal_documents],
        }
    }
    if english:
        payload["reviewer_language"] = "English"
    return Message(role="user", text=json.dumps(payload, ensure_ascii=False))


def _sanitize_value(value: Any, public_pdf_urls: frozenset[str]) -> Any:
    if isinstance(value, Mapping):
        clean: dict[str, Any] = {}
        for key, item in value.items():
            key_str = str(key)
            if key_str.lower() in SENSITIVE_INPUT_FIELDS or key_str == "url":
                continue
            if key_str == "source_url":
                if is_public_pdf_page(item, public_pdf_urls):
                    clean[key_str] = item
                continue
            clean[key_str] = _sanitize_value(item, public_pdf_urls)
        return clean
    if isinstance(value, list):
        return [_sanitize_value(item, public_pdf_urls) for item in value]
    if isinstance(value, str) and any(
        kind in _PII_VALUE_KINDS for kind in find_pii(value)
    ):
        return "[đã ẩn]"
    return display_value(value)


def _sanitize_tool_result(
    response: ToolResponse, public_pdf_urls: frozenset[str] = frozenset()
) -> dict[str, Any]:
    """Strip sensitive fields, PII and unrelated URLs from the model payload, and round its
    numbers as a reader sees them (`display_value`)."""
    raw = response.as_dict()
    meta = {
        key: raw["meta"][key]
        for key in _LLM_META_KEYS
        if raw["meta"].get(key) is not None
    }
    return {
        "status": raw["status"],
        "data": _sanitize_value(raw["data"], public_pdf_urls),
        "meta": _sanitize_value(meta, public_pdf_urls),
    }


def _format_validation_error(tool_name: str, exc: ValidationError) -> str:
    details = []
    for err in exc.errors()[:5]:
        loc = ".".join(str(part) for part in err.get("loc", ()))
        msg = str(err.get("msg", "invalid value"))
        details.append(f"{loc}: {msg}" if loc else msg)
    return f"Invalid arguments for '{tool_name}': {'; '.join(details)}"


def _tool_unavailable() -> ToolResponse:
    return ToolResponse(
        status="error",
        data={"error": "TOOL_UNAVAILABLE"},
        meta=ToolMeta(source="assistant", latency_ms=0),
    )


def _execute_tool(
    name: str,
    raw_arguments: Mapping[str, Any],
    tools: ToolRegistry,
    catalog: AssistantCatalog,
) -> tuple[ExecutedCall | None, ChatToolCall | None, dict[str, Any]]:
    """Validate and dispatch one data tool call inside a single `tool.call` span."""
    with observe("tool.call", tool=name) as tool_obs:
        if name not in TOOL_MODELS or name not in tools:
            tool_obs.note(status="error", reason="unknown_tool")
            allowed = ", ".join((*TOOL_MODELS, DECLINE_TOOL_NAME))
            return (
                None,
                None,
                {"error": f"Unknown tool '{name}'. Available tools: {allowed}."},
            )

        param_model, _ = TOOL_MODELS[name]
        try:
            validated = param_model.model_validate(dict(raw_arguments))
        except ValidationError as exc:
            tool_obs.note(status="error", reason="invalid_arguments")
            return None, None, {"error": _format_validation_error(name, exc)}

        clean_args = validated.model_dump(mode="json", exclude_none=True)
        try:
            raw_result = tools[name](**clean_args)
            response = validate_tool_output(name, raw_result)
        except Exception as exc:
            tool_obs.note(error_type=type(exc).__name__)
            response = _tool_unavailable()

        tool_obs.note(status=response.status, latency_ms=response.meta.latency_ms)
        executed = ExecutedCall(name=name, arguments=clean_args, response=response)
        call_log = ChatToolCall(
            name=name,
            status=response.status,
            latency_ms=response.meta.latency_ms,
            args_summary=summarize_args(name, clean_args, response, catalog),
        )
        return (
            executed,
            call_log,
            _sanitize_tool_result(
                response, frozenset(doc.url for doc in catalog.legal_documents)
            ),
        )


def _refused_response(
    *,
    message_id: str,
    answer_markdown: str,
    started: float,
) -> ChatResponse:
    return ChatResponse(
        message_id=message_id,
        status="refused",
        answer_markdown=answer_markdown,
        blocks=[],
        scope=None,
        followups=[],
        citations=[],
        tools_called=[],
        latency_ms=int((perf_counter() - started) * 1000),
    )


def converse(
    request: ChatRequest,
    *,
    llm: LLMClient,
    tools: ToolRegistry,
    last_days: Mapping[CalendarMode, date],
    memory: ConversationMemory | None = None,
    catalog: AssistantCatalog,
    first_file_day: date | None = None,
) -> tuple[ChatResponse, ConversationMemory, TurnAudit]:
    """Run one guarded, model-driven assistant turn with deterministic fallback."""
    started = perf_counter()
    message_id = str(uuid4())
    previous = memory or ConversationMemory()

    with observe("assistant.turn") as turn_obs:
        if block := check_input(request.query):
            turn_obs.note(
                steps=0,
                tool_calls=0,
                stop_reason="blocked",
                outcome="blocked",
                block=block.reason,
            )
            return (
                _refused_response(
                    message_id=message_id,
                    answer_markdown=block.refusal_message,
                    started=started,
                ),
                previous,
                TurnAudit(
                    guardrail_allowed=False,
                    guardrail_category=block.reason,
                    output_guardrail_passed=False,
                    output_guardrail_issues=[],
                    stop_reason="blocked",
                ),
            )

        specs = build_tool_specs()
        messages: list[Message] = [
            _build_context_message(
                last_days,
                first_file_day,
                catalog,
                english=is_english_query(request.query),
            ),
            *previous.to_messages(),
            Message(role="user", text=request.query),
        ]
        executed: list[ExecutedCall] = []
        tool_outputs: list[dict[str, Any]] = []
        calls_log: list[ChatToolCall] = []
        audit_issues: list[OutputIssue] = []

        def execute(name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
            call, log, payload = _execute_tool(name, arguments, tools, catalog)
            if call is not None and log is not None:
                executed.append(call)
                tool_outputs.append(
                    {"tool_name": call.name, "result": call.response.as_dict()}
                )
                calls_log.append(log)
            return payload

        steps = 0
        used_fallback = False
        retrying = False
        stop_reason: StopReason = "fallback"
        final_answer = ""
        decline_reason: DeclineReason | None = None
        unresolved_period = False

        while steps < MAX_STEPS:
            steps += 1
            closing = steps == MAX_STEPS or retrying
            if steps == MAX_STEPS:
                stop_reason = "step_cap"
            try:
                step = llm.step(
                    prompt_id=SYSTEM_PROMPT_ID,
                    messages=messages,
                    tools=() if closing else specs,
                )
            except LLMUnavailable:
                break

            if step.tool_calls:
                if closing:
                    break
                decline_request = next(
                    (
                        c
                        for c in step.tool_calls[:MAX_TOOL_CALLS]
                        if c.name == DECLINE_TOOL_NAME
                    ),
                    None,
                )
                decline_error: str | None = None
                if decline_request is not None:
                    try:
                        decline_reason = DeclineParams.model_validate(
                            decline_request.arguments
                        ).reason
                    except ValidationError as exc:
                        decline_error = _format_validation_error(DECLINE_TOOL_NAME, exc)
                    else:
                        break

                messages.append(Message(role="assistant", tool_calls=step.tool_calls))
                for index, call in enumerate(step.tool_calls):
                    if index >= MAX_TOOL_CALLS:
                        payload = {"error": "Tool call limit reached for this step."}
                    elif decline_error is not None:
                        payload = {
                            "error": decline_error
                            if call is decline_request
                            else "Skipped because the decline call had invalid arguments."
                        }
                    else:
                        payload = execute(call.name, call.arguments)
                    messages.append(
                        Message(
                            role="tool",
                            tool_call_id=call.id,
                            tool_name=call.name,
                            result=payload,
                            public_pdf_urls=frozenset(
                                doc.url for doc in catalog.legal_documents
                            ),
                        )
                    )
                continue

            draft = step.text.strip()
            checked = check_output(draft, tool_outputs, user_text=request.query)
            if checked.passed:
                final_answer = draft
                if stop_reason != "step_cap":
                    stop_reason = "answered"
                break

            audit_issues.extend(checked.issues)
            if closing:
                break
            retrying = True
            # The rejected draft can contain sensitive data. Send only the issue descriptions.
            messages.append(Message(role="user", text=retry_feedback(checked)))

        historical_plan = None
        if decline_reason == "future_data" and mentions_replay_period(request.query):
            candidate = plan_fallback(
                request.query, last_days, first_file_day, catalog, memory=previous
            )
            if (
                isinstance(candidate, list)
                and candidate
                and all(
                    (end := call.arguments.get("end_date")) is not None
                    and date.fromisoformat(end) <= last_days["business"]
                    for call in candidate
                )
            ):
                historical_plan = candidate
                decline_reason = None

        if decline_reason is None and not final_answer:
            used_fallback = True
            # A rejected draft can be replaced using the evidence already gathered.
            if executed and audit_issues and historical_plan is None:
                decline_reason = fallback_refusal(request.query)
            else:
                plan = historical_plan or plan_fallback(
                    request.query,
                    last_days=last_days,
                    first_file_day=first_file_day,
                    catalog=catalog,
                    memory=previous,
                )
                if plan == "unresolved_period":
                    unresolved_period = True
                    decline_reason = "out_of_scope"
                elif isinstance(plan, str):
                    decline_reason = plan
                else:
                    model_calls = executed.copy()
                    executed.clear()
                    tool_outputs.clear()
                    for planned in plan:
                        params, _ = TOOL_MODELS[planned.name]
                        arguments = params.model_validate(planned.arguments).model_dump(
                            mode="json", exclude_none=True
                        )
                        matching = next(
                            (
                                call
                                for call in model_calls
                                if call.name == planned.name
                                and call.arguments == arguments
                            ),
                            None,
                        )
                        if matching is None:
                            execute(planned.name, planned.arguments)
                        else:
                            executed.append(matching)
                            tool_outputs.append(
                                {
                                    "tool_name": matching.name,
                                    "result": matching.response.as_dict(),
                                }
                            )
            if decline_reason is None:
                final_answer = render_fallback_answer(
                    [(c.name, c.response) for c in executed], query=request.query
                )

        if decline_reason is not None:
            stop_reason = "declined"
            final_answer = REFUSAL_TEXTS[decline_reason]
            if unresolved_period:
                available = available_replay_dates(last_days, first_file_day)
                final_answer = "Tôi chưa xác định được khoảng ngày bạn hỏi."
                if available:
                    # The replay clock supplies these dates independently of the request.
                    tool_outputs.append({"available_replay_dates": available})
                    for mode, window in available.items():
                        label = "lịch file" if mode == "file" else "lịch nghiệp vụ"
                        final_answer += f" Dữ liệu {label} có từ {window['start_date']} đến {window['end_date']}."
                else:
                    final_answer += " Hiện chưa có ngày replay nào có dữ liệu."

        output_passed = True
        if used_fallback or decline_reason is not None:
            checked = check_output(final_answer, tool_outputs, user_text=request.query)
            if not checked.passed:
                audit_issues.extend(checked.issues)
                final_answer = "Hiện chưa thể trình bày câu trả lời cho yêu cầu này."
                checked = check_output(
                    final_answer, tool_outputs, user_text=request.query
                )
            output_passed = checked.passed

        if decline_reason is not None:
            turn_obs.note(
                steps=steps,
                tool_calls=len(calls_log),
                stop_reason=stop_reason,
                outcome="declined",
                decline_reason=decline_reason,
            )
            return (
                _refused_response(
                    message_id=message_id, answer_markdown=final_answer, started=started
                ),
                previous,
                TurnAudit(
                    guardrail_allowed=False,
                    guardrail_category=decline_reason,
                    output_guardrail_passed=output_passed,
                    output_guardrail_issues=audit_issues,
                    stop_reason=stop_reason,
                ),
            )

        status: Literal["ok", "empty", "error"]
        if not executed or any(c.response.status == "ok" for c in executed):
            status = "ok"
        elif all(c.response.status == "error" for c in executed):
            status = "error"
        else:
            status = "empty"

        blocks, citations, followups = build_presentation(executed, answer=final_answer)
        scope = build_scope(executed)

        turn_obs.note(
            steps=steps,
            tool_calls=len(calls_log),
            stop_reason=stop_reason,
            outcome="fallback" if used_fallback else "llm",
        )

    next_memory = (
        previous.append(user_text=request.query, assistant_text=final_answer)
        if status in ("ok", "empty")
        else previous
    )
    return (
        ChatResponse(
            message_id=message_id,
            status=status,
            answer_markdown=final_answer,
            blocks=blocks,
            scope=scope,
            followups=followups,
            citations=citations,
            tools_called=calls_log,
            latency_ms=int((perf_counter() - started) * 1000),
        ),
        next_memory,
        TurnAudit(
            guardrail_allowed=True,
            guardrail_category="allowed",
            output_guardrail_passed=output_passed,
            output_guardrail_issues=audit_issues,
            stop_reason=stop_reason,
        ),
    )
