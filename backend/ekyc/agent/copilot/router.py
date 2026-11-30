"""Translate reviewer queries into closed, read-only tool choices."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, NamedTuple, get_args

from pydantic import BaseModel, ConfigDict, Field

from ekyc.agent.copilot.guardrails import _normalize
from ekyc.agent.llm import FunctionArguments, LLMClient, LLMUnavailable
from ekyc.contracts.chatbot import CalendarMode, PaymentFormat, VelocityRuleId

RULE_IDS = (
    *get_args(VelocityRuleId),
    "T1",
    "CHECK_ERROR",
    "PSI_DRIFT_FLAG",
    "AML_NETWORK_CLUSTER",
    "SHORT_CYCLE",
    "PASS_THROUGH_DAYS",
    "SENT_TODAY_SHARE",
    "CROSS_CURRENCY",
    "PAYMENT_FORMAT",
)
_TERMS = (
    (r"smurfing|structuring|chia nho giao dich", "smurfing"),
    (r"large value transaction|giao dich gia tri lon", "large_value_txn"),
    (r"layering", "layering"),
    (r"mule(?: account)?|tai khoan trung gian", "mule_account"),
    (r"str|bao cao giao dich dang ngo", "str"),
    (r"treeshap", "treeshap"),
    (r"fx_v1", "fx_v1"),
    (r"hitl|watch|lock|dismiss|d-008", "hitl_alert_actions"),
    (r"psi|drift", "psi_drift"),
)
_DATES = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_RANK = re.compile(r"\b(?:nhieu nhat|noi bat nhat|top|most frequent|leading)\b")
_TREND = re.compile(
    r"\b(?:xu huong|bien dong|tang dot bien|tang manh|trend|trends|spike)\b"
)
_SPIKE = re.compile(r"\b(?:tang dot bien|tang manh nhat|spike|surge)\b")
_SUMMARY = re.compile(r"\b(?:tom tat|tong hop|summary|summarize)\b")
_EXPLAIN = re.compile(r"\b(?:giai thich|dinh nghia|la gi|explain|what is|describe)\b")
_RULE_QUESTION = re.compile(r"\b(?:quy tac|nguong|threshold|rule code|rule id)\b")
_EXPLICIT_RULE = re.compile(
    r"\b(?:ma quy chuan(?: aml)?|quy chuan aml|luat aml|aml rule|rule code|rule id)"
    r"(?:\s*[:#]\s*|\s+)"
    r"(?!(?:aml|code|id|la|nao|hien|tuong|khong|trong|thuoc|that|means?)\b)"
    r"([a-z][a-z0-9_-]{1,63})(?![\w-])"
)
_RULE_FOLLOWUP = re.compile(
    r"(?:(?:hay )?giai thich (?:luat|ma|quy chuan) (?:do|nay)(?: giup toi)?|"
    r"(?:luat|ma|quy chuan) (?:do|nay) la gi|explain (?:that|this) (?:rule|code)|"
    r"what (?:about|does) (?:that|this) rule(?: mean)?)"
)


class ConversationMemory(BaseModel):
    model_config = ConfigDict(extra="forbid")
    calendar_mode: CalendarMode = "business"
    start_date: date | None = None
    end_date: date | None = None
    rule_id: str | None = None


class ToolCall(NamedTuple):
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolPlan:
    calls: list[ToolCall]
    context: ConversationMemory
    rank_spike_day: bool
    explain_top_rule: bool


class SelectTool(FunctionArguments):
    """Select the index of the next read-only tool call."""

    index: int = Field(
        ge=0, strict=True, description="Zero-based index of an existing option."
    )


_TOOL_DESCRIPTIONS = {
    "get_aml_summary": "Read alert totals, monitored counts, and reviewer status for the requested dates.",
    "get_aml_trends": "Read time-series and tool-calculated changes for the requested dates.",
    "get_top_flagged_rules": "Rank observed velocity rules and SHAP reasons for the requested dates.",
    "get_channel_and_currency_breakdown": "Break down flagged transactions by payment channel and original currency.",
    "get_aml_drift_and_network_overview": "Read observed PSI and current replay network clusters.",
    "list_aml_rules": "List documented rule categories. For an explicit rule code, use rule detail.",
    "get_aml_rule_detail": "Look up one exact rule code. A missing code yields not_found.",
    "lookup_banking_term": "Look up an AML term or reviewer workflow in the curated glossary.",
}


def select_tool(llm: LLMClient, category: str, pending: list[ToolCall]) -> ToolCall:
    try:
        choice = llm.structured(
            prompt_id="copilot_router/v2",
            data={
                "category": category,
                "options": [
                    {
                        "name": call.name,
                        "description": _TOOL_DESCRIPTIONS[call.name],
                        "arguments": {}
                        if call.name == "get_aml_rule_detail"
                        and call.arguments["rule_id"] not in RULE_IDS
                        else call.arguments,
                    }
                    for call in pending
                ],
            },
            schema=SelectTool,
        )
        if 0 <= choice.index < len(pending):
            return pending.pop(choice.index)
    except LLMUnavailable:
        pass
    return pending.pop(0)


def prepare_query(
    query: str, last_days: Mapping[CalendarMode, date], memory: ConversationMemory
) -> tuple[str, CalendarMode, list[date]]:
    text = _normalize(query)
    dates = []
    for value in _DATES.findall(text):
        dates.append(date.fromisoformat(value))
    calendar: CalendarMode = "business"
    if re.search(r"\b(?:lich file|file calendar|file dates?)\b", text) or (
        dates
        and min(dates).year == last_days["file"].year
        and last_days["file"].year != last_days["business"].year
    ):
        calendar = "file"
    if (
        _RULE_FOLLOWUP.fullmatch(text.rstrip("?.!"))
        and memory.rule_id is not None
        and memory.rule_id in RULE_IDS
    ):
        text = f"giai thich luat aml {memory.rule_id.lower()}"
        calendar = memory.calendar_mode
    elif re.search(r"\b(?:giai doan do|cung ky|same period|same date range)\b", text):
        if not dates and memory.start_date and memory.end_date:
            dates = [memory.start_date, memory.end_date]
            calendar = memory.calendar_mode
    return text, calendar, dates


def plan_tools(
    text: str, category: str, calendar: CalendarMode, dates: list[date], last_day: date
) -> ToolPlan:
    end = max(dates, default=last_day)
    start = min(dates, default=end)
    span = re.search(r"\b(\d{1,3}) (?:ngay|days)\b", text)
    trend = category == "ALLOWED_TREND_ANALYSIS" or bool(
        _TREND.search(text) or _SPIKE.search(text)
    )
    if not dates:
        if re.search(r"\b(?:hom qua|yesterday)\b", text):
            end -= timedelta(days=1)
        days = max(1, int(span[1])) if span else (7 if trend else 1)
        start = end - timedelta(days=days - 1)
    params = {
        "calendar_mode": calendar,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    }
    rule_ids = [code for code in RULE_IDS if re.search(rf"\b{code.lower()}\b", text)][
        :2
    ]
    explicit_rule = _EXPLICIT_RULE.search(text)
    if explicit_rule and explicit_rule[1].upper() not in rule_ids:
        rule_ids.append(explicit_rule[1].upper())
    explain = bool(_EXPLAIN.search(text))
    rule_detail = bool(rule_ids) and (
        explain or _RULE_QUESTION.search(text) or category == "ALLOWED_RULE_EXPLANATION"
    )
    mentions_rule = bool(re.search(r"\b(?:luat|quy chuan|rules?|ma ly do)\b", text))
    ranking = bool(_RANK.search(text)) and mentions_rule
    rank_spike_day = (
        bool(_SPIKE.search(text)) and mentions_rule and explain and not rule_ids
    )
    calls: list[ToolCall] = []
    if trend and (not ranking or _TREND.search(text) or rank_spike_day):
        arguments = {**params}
        if rule_ids and rule_ids[0] in get_args(VelocityRuleId):
            arguments.update(group_by="velocity_rule", rule_id=rule_ids[0])
        elif re.search(r"\b(?:kenh|payment format)\b", text):
            arguments["group_by"] = "payment_format"
        elif re.search(r"\b(?:tien te|currency)\b", text):
            arguments["group_by"] = "currency"
        calls.append(ToolCall("get_aml_trends", arguments))
    if ranking and not rank_spike_day:
        calls.append(ToolCall("get_top_flagged_rules", params))
    if (
        category == "ALLOWED_DAILY_SUMMARY" and not trend and not ranking
    ) or _SUMMARY.search(text):
        summary = {**params}
        for payment in get_args(PaymentFormat):
            if re.search(rf"\b{payment.lower()}\b", text):
                summary["payment_format"] = payment
                break
        calls.append(ToolCall("get_aml_summary", summary))
    if category == "ALLOWED_CHANNEL_CURRENCY":
        calls.append(ToolCall("get_channel_and_currency_breakdown", params))
    if (
        category == "ALLOWED_DRIFT_NETWORK_MONITORING"
        and not ranking
        and not rule_detail
    ):
        calls.append(ToolCall("get_aml_drift_and_network_overview", params))
    if rule_detail:
        calls.extend(
            ToolCall("get_aml_rule_detail", {"rule_id": code}) for code in rule_ids
        )
    if category == "ALLOWED_BANKING_AML_KNOWLEDGE" or explain:
        term = next(
            (key for pattern, key in _TERMS if re.search(rf"\b(?:{pattern})\b", text)),
            None,
        )
        if term:
            calls.append(ToolCall("lookup_banking_term", {"term": term}))
    if not calls:
        calls.append(ToolCall("list_aml_rules", {}))
    return ToolPlan(
        calls=calls,
        context=ConversationMemory(
            calendar_mode=calendar, start_date=start, end_date=end
        ),
        rank_spike_day=rank_spike_day,
        explain_top_rule=(ranking and explain and not rule_ids) or rank_spike_day,
    )
