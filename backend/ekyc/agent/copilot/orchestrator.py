"""Model-driven tool-calling loop for the AML reviewer copilot."""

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

from ekyc.agent.copilot.catalog import CopilotCatalog
from ekyc.agent.copilot.fallback import plan_fallback, render_fallback_answer
from ekyc.agent.copilot.guardrails import (
    REFUSAL_TEXTS,
    DeclineParams,
    OutputIssue,
    check_input,
    check_output,
    retry_feedback,
)
from ekyc.agent.copilot.memory import ConversationMemory
from ekyc.agent.copilot.presentation import (
    ExecutedCall,
    build_presentation,
    build_scope,
    summarize_args,
)
from ekyc.agent.guardrails.pii import SENSITIVE_INPUT_FIELDS, find_pii
from ekyc.agent.llm import LLMClient, LLMUnavailable, Message, ToolSpec
from ekyc.contracts.chatbot import TOOL_MODELS, CalendarMode, ToolMeta, ToolResponse
from ekyc.contracts.chatbot_api import (
    ChatRequest,
    ChatResponse,
    ChatToolCall,
    validate_tool_output,
)
from ekyc.observe import observe

SYSTEM_PROMPT_ID: Final = "copilot_system/v1"
DECLINE_TOOL_NAME: Final = "decline"
MAX_STEPS: Final = 6

StopReason = Literal["answered", "step_cap", "fallback", "blocked"]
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
    catalog: CopilotCatalog,
) -> Message:
    """Typed replay and catalog context sent as a separate message, never in instructions."""
    file_last = last_days["file"]
    biz_last = last_days["business"]
    if first_file_day is not None:
        offset = biz_last - file_last
        biz_first = first_file_day + offset
        avail_file: dict[str, str] | None = {
            "start_date": first_file_day.isoformat(),
            "end_date": file_last.isoformat(),
        }
        avail_biz: dict[str, str] | None = {
            "start_date": biz_first.isoformat(),
            "end_date": biz_last.isoformat(),
        }
    else:
        avail_file = None
        avail_biz = None

    payload = {
        "replay_context": {
            "has_data": first_file_day is not None,
            "today_business_date": biz_last.isoformat(),
            "today_file_date": file_last.isoformat(),
            "available_business_dates": avail_biz,
            "available_file_dates": avail_file,
            "default_calendar_mode": "business",
            "rule_count": len(catalog.rule_ids),
            "legal_document_ids": [doc.doc_id for doc in catalog.legal_documents],
        }
    }
    return Message(role="user", text=json.dumps(payload, ensure_ascii=False))


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        clean: dict[str, Any] = {}
        for key, item in value.items():
            key_str = str(key)
            if key_str.lower() in SENSITIVE_INPUT_FIELDS or key_str == "url":
                continue
            clean[key_str] = _sanitize_value(item)
        return clean
    if isinstance(value, list):
        return [_sanitize_value(item) for item in value]
    if isinstance(value, str):
        if any(kind in _PII_VALUE_KINDS for kind in find_pii(value)):
            return "[đã ẩn]"
        return value
    return value


def _sanitize_tool_result(response: ToolResponse) -> dict[str, Any]:
    """Strip sensitive keys, raw URLs, unmasked PII, and noisy meta before sending to the LLM."""
    raw = response.as_dict()
    meta = {
        key: raw["meta"][key]
        for key in _LLM_META_KEYS
        if raw["meta"].get(key) is not None
    }
    return {
        "status": raw["status"],
        "data": _sanitize_value(raw["data"]),
        "meta": _sanitize_value(meta),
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
        meta=ToolMeta(source="copilot", latency_ms=0),
    )


def _execute_tool(
    name: str,
    raw_arguments: Mapping[str, Any],
    tools: ToolRegistry,
    catalog: CopilotCatalog,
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
        except Exception:
            response = _tool_unavailable()

        tool_obs.note(status=response.status, latency_ms=response.meta.latency_ms)
        executed = ExecutedCall(name=name, arguments=clean_args, response=response)
        call_log = ChatToolCall(
            name=name,
            status=response.status,
            latency_ms=response.meta.latency_ms,
            args_summary=summarize_args(name, clean_args, response, catalog),
        )
        return executed, call_log, _sanitize_tool_result(response)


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
    catalog: CopilotCatalog,
    first_file_day: date | None = None,
) -> tuple[ChatResponse, ConversationMemory, TurnAudit]:
    """Run one guarded, model-driven copilot turn with deterministic fallback."""
    started = perf_counter()
    message_id = str(uuid4())
    previous = memory or ConversationMemory()

    with observe("copilot.turn") as turn_obs:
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
            _build_context_message(last_days, first_file_day, catalog),
            *previous.to_messages(),
            Message(role="user", text=request.query),
        ]
        executed: list[ExecutedCall] = []
        tool_outputs: list[dict[str, Any]] = []
        calls_log: list[ChatToolCall] = []
        audit_issues: list[OutputIssue] = []

        steps = 0
        stop_reason: StopReason = "answered"
        span_outcome: Literal["llm", "fallback", "blocked"] = "llm"
        output_passed = True
        final_answer = ""

        def run_deterministic_fallback() -> str:
            if not executed:
                for planned in plan_fallback(
                    request.query,
                    last_days=last_days,
                    first_file_day=first_file_day,
                    catalog=catalog,
                ):
                    ex, log_entry, _ = _execute_tool(
                        planned.name, planned.arguments, tools, catalog
                    )
                    if ex is not None and log_entry is not None:
                        executed.append(ex)
                        tool_outputs.append(
                            {"tool_name": ex.name, "result": ex.response.as_dict()}
                        )
                        calls_log.append(log_entry)
            return render_fallback_answer([(c.name, c.response) for c in executed])

        for step_idx in range(MAX_STEPS):
            is_final = step_idx == MAX_STEPS - 1
            offered: tuple[ToolSpec, ...] = () if is_final else specs
            try:
                step = llm.step(
                    prompt_id=SYSTEM_PROMPT_ID,
                    messages=messages,
                    tools=offered,
                )
            except LLMUnavailable:
                stop_reason = "fallback"
                span_outcome = "fallback"
                final_answer = run_deterministic_fallback()
                break

            steps += 1

            if step.tool_calls:
                decline_req = next(
                    (c for c in step.tool_calls if c.name == DECLINE_TOOL_NAME),
                    None,
                )
                if decline_req is not None:
                    try:
                        declined = DeclineParams.model_validate(decline_req.arguments)
                    except ValidationError as exc:
                        if not is_final:
                            messages.append(
                                Message(
                                    role="assistant",
                                    text=step.text,
                                    tool_calls=step.tool_calls,
                                )
                            )
                            for req in step.tool_calls:
                                err = (
                                    _format_validation_error(DECLINE_TOOL_NAME, exc)
                                    if req is decline_req
                                    else "Ignored because decline call had invalid arguments."
                                )
                                messages.append(
                                    Message(
                                        role="tool",
                                        tool_call_id=req.id,
                                        tool_name=req.name,
                                        result={"error": err},
                                    )
                                )
                            continue
                        stop_reason = "step_cap"
                        span_outcome = "fallback"
                        final_answer = run_deterministic_fallback()
                        break

                    turn_obs.note(
                        steps=steps,
                        tool_calls=len(calls_log),
                        stop_reason="blocked",
                        outcome="blocked",
                        decline_reason=declined.reason,
                    )
                    return (
                        _refused_response(
                            message_id=message_id,
                            answer_markdown=REFUSAL_TEXTS[declined.reason],
                            started=started,
                        ),
                        previous,
                        TurnAudit(
                            guardrail_allowed=False,
                            guardrail_category=declined.reason,
                            output_guardrail_passed=False,
                            output_guardrail_issues=[],
                            stop_reason="blocked",
                        ),
                    )

                if is_final:
                    stop_reason = "step_cap"
                    span_outcome = "fallback"
                    final_answer = run_deterministic_fallback()
                    break

                messages.append(
                    Message(
                        role="assistant",
                        text=step.text,
                        tool_calls=step.tool_calls,
                    )
                )
                for req in step.tool_calls:
                    ex, log_entry, payload = _execute_tool(
                        req.name, req.arguments, tools, catalog
                    )
                    if ex is not None and log_entry is not None:
                        executed.append(ex)
                        tool_outputs.append(
                            {"tool_name": ex.name, "result": ex.response.as_dict()}
                        )
                        calls_log.append(log_entry)
                    messages.append(
                        Message(
                            role="tool",
                            tool_call_id=req.id,
                            tool_name=req.name,
                            result=payload,
                        )
                    )
                continue

            # Model answered with text (no tool calls).
            draft = step.text.strip()
            stop_reason = "step_cap" if is_final else "answered"
            checked = check_output(draft, tool_outputs)
            if checked.passed:
                final_answer = draft
                output_passed = True
                span_outcome = "llm"
                break

            audit_issues.extend(checked.issues)
            messages.append(Message(role="assistant", text=draft))
            messages.append(Message(role="user", text=retry_feedback(checked)))
            try:
                retry_step = llm.step(
                    prompt_id=SYSTEM_PROMPT_ID,
                    messages=messages,
                    tools=(),
                )
            except LLMUnavailable:
                stop_reason = "fallback"
                span_outcome = "fallback"
                output_passed = False
                final_answer = run_deterministic_fallback()
                break

            steps += 1
            retry_draft = retry_step.text.strip()
            rechecked = check_output(retry_draft, tool_outputs)
            if rechecked.passed:
                final_answer = retry_draft
                output_passed = True
                span_outcome = "llm"
            else:
                audit_issues.extend(rechecked.issues)
                stop_reason = "fallback"
                span_outcome = "fallback"
                output_passed = False
                final_answer = run_deterministic_fallback()
            break

        status: Literal["ok", "empty", "error"]
        if not executed or any(c.response.status == "ok" for c in executed):
            status = "ok"
        elif all(c.response.status == "error" for c in executed):
            status = "error"
        else:
            status = "empty"

        official_urls = {doc.doc_id: doc.url for doc in catalog.legal_documents}
        blocks, citations, followups = build_presentation(
            executed, official_urls=official_urls
        )
        scope = build_scope(executed)

        turn_obs.note(
            steps=steps,
            tool_calls=len(calls_log),
            stop_reason=stop_reason,
            outcome=span_outcome,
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
