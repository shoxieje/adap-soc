"""Translate reviewer queries into closed, read-only tool choices."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, NamedTuple, get_args

from pydantic import BaseModel, ConfigDict, Field

from ekyc.agent.copilot.guardrails import _normalize
from ekyc.agent.llm import FunctionArguments, LLMClient, LLMUnavailable
from ekyc.contracts.chatbot import (
    TOP_K_BREAKDOWN_MAX,
    TOP_K_RULES_MAX,
    CalendarMode,
    PaymentFormat,
    VelocityRule,
)

_LEGAL_REFERENCE = re.compile(
    r"\b(?:dieu|article)\s+\d{1,3}[a-z]?\b|"
    r"\b\d{1,3}/\d{4}/(?:tt[-–]nhnn|nd[-–]cp|qh\d{1,2})\b"
)
_ARTICLE = re.compile(r"\b(?:dieu|article)\s+(\d{1,3}[a-z]?)\b")
_CLAUSE = re.compile(r"\b(?:khoan|clause|paragraph)\s+(\d{1,3})\b")
_POINT = re.compile(r"\b(?:điểm|diem|point)\s+([a-zđ])\b", re.IGNORECASE)
LEGAL_REF = re.compile(
    r"[A-Z][A-Z0-9_]+/D[0-9]+[a-z]?(?:/K[0-9]+(?:/P[a-zđ])?)?", re.IGNORECASE
)
_LIST_LEGAL = re.compile(
    r"\b(?:van ban phap ly|van ban phap luat|legal documents?|legal texts?)\b"
)
_SEARCH_LEGAL = re.compile(
    r"\b(?:tim(?: kiem)?|tra cuu|find|search(?: for)?|look up)\b.{0,35}"
    r"\b(?:dieu luat|quy dinh|dieu khoan|legal (?:articles?|provisions?)|laws?|regulations?)\b"
)
_LEGAL_BASIS = re.compile(
    r"\b(?:luat nao|dieu nao|co so phap ly|can cu phap ly|"
    r"which (?:law|article|regulation)|legal basis)\b"
)
_CHANNEL = re.compile(
    r"\b(?:kenh(?: thanh toan)?|payment[_ ]channels?|payment[_ ]formats?)\b"
)
_CURRENCY = re.compile(r"\b(?:tien te|nguyen te|currenc(?:y|ies))\b")
_REVIEW_STATUS = {
    "open": r"open|dang mo|chua xu ly",
    "in_review": r"in[_ ]review|dang tham dinh",
    "decided": r"decided|da quyet dinh",
}
_TOP_K = re.compile(r"\btop\s+([0-9]+)\b(?![.,][0-9])")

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
    r"\b(?:ma quy chuan(?: aml)?|quy chuan aml|luat aml|ma ly do|aml rule(?: code| id)?|rule code|rule id|reason code)"
    r"(?:\s*[:#]\s*|\s+)([a-z][a-z0-9_-]{1,63})(?![\w-])"
)
_LIST_RULES = re.compile(
    r"\b(?:liet ke|danh sach|tat ca|list|catalog(?:ue)?|all)\b.{0,50}"
    r"\b(?:quy chuan|luat toc do|aml rules?|rule codes?)\b"
)
_RULE_FOLLOWUP = re.compile(
    r"(?:(?:hay )?giai thich (?:luat|ma|quy chuan) (?:do|nay)(?: giup toi)?|"
    r"(?:luat|ma|quy chuan) (?:do|nay) la gi|explain (?:that|this) (?:rule|code)|"
    r"what (?:about|does) (?:that|this) rule(?: mean)?)"
)


class LegalSource(NamedTuple):
    doc_id: str
    url: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class RoutingCatalog:
    rule_ids: tuple[str, ...]
    glossary_aliases: tuple[str, ...]
    term_names: Mapping[str, str]
    currencies: tuple[str, ...]
    legal_documents: tuple[LegalSource, ...] = ()
    glossary_names: Mapping[str, str] | None = None


def _mentioned(text: str, phrase: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(_normalize(phrase))}(?!\w)", text))


def find_glossary_term(text: str, catalog: RoutingCatalog) -> str | None:
    if reference := _LEGAL_REFERENCE.search(text):
        return reference[0]
    return next(
        (alias for alias in catalog.glossary_aliases if _mentioned(text, alias)), None
    )


def _glossary_keyword(text: str, catalog: RoutingCatalog) -> str:
    if term := find_glossary_term(text, catalog):
        return (
            catalog.glossary_names.get(term, term) if catalog.glossary_names else term
        )
    keyword = re.sub(
        r"^(?:hay )?(?:giai thich|dinh nghia|what is|what does|explain|define)\s+",
        "",
        text,
    )
    keyword = re.split(
        r"\s+(?:la gi|co nghia gi|noi gi|mean|trong aml)\b", keyword, maxsplit=1
    )[0]
    return keyword.strip(" ?!.,:") or text


class ConversationMemory(BaseModel):
    model_config = ConfigDict(extra="forbid")
    calendar_mode: CalendarMode = "business"
    start_date: date | None = None
    end_date: date | None = None
    rule_id: str | None = None
    legal_ref: str | None = None


class ToolCall(NamedTuple):
    name: str
    arguments: dict[str, Any]


def canonical_legal_ref(ref: str) -> str:
    return "/".join(
        [
            ref.partition("/")[0].upper(),
            *(part[0].upper() + part[1:].lower() for part in ref.split("/")[1:]),
        ]
    )


def plan_legal_tool(
    text: str, catalog: RoutingCatalog, previous_ref: str | None, *, original_query: str
) -> ToolCall | None:
    if direct := re.search(
        rf"(?<![\w/]){LEGAL_REF.pattern}(?![\w/])", original_query, re.IGNORECASE
    ):
        return ToolCall("get_legal_article", {"ref": canonical_legal_ref(direct[0])})
    documents = [
        doc.doc_id
        for doc in catalog.legal_documents
        if any(_mentioned(text, alias) for alias in doc.aliases)
    ]
    doc_id = documents[0] if len(documents) == 1 else None
    article, clause, point = (
        _ARTICLE.search(text),
        _CLAUSE.search(text),
        _POINT.search(original_query),
    )
    previous_parts = previous_ref.split("/") if previous_ref else []
    if article and (doc_id or previous_parts):
        ref = f"{doc_id or previous_parts[0]}/D{article[1]}"
    elif (clause or point) and not article and len(previous_parts) >= 2:
        ref = "/".join(previous_parts[:2])
    else:
        ref = ""
    if ref:
        if clause:
            ref += f"/K{clause[1]}"
        elif point and len(previous_parts) >= 3 and not article:
            ref += f"/{previous_parts[2]}"
        if point and "/K" in ref:
            ref += f"/P{point[1].lower()}"
        return ToolCall("get_legal_article", {"ref": ref})
    if search := _SEARCH_LEGAL.search(text):
        remainder = re.sub(
            r"^(?:ve|cho|about|on|regarding)\s+", "", text[search.end() :].strip()
        )
        keyword = find_glossary_term(remainder, catalog)
        query = (keyword or remainder).strip(" ?!.,:")[:200]
        if query:
            return ToolCall(
                "search_legal_articles",
                {"query": query, **({"doc_id": doc_id} if doc_id else {})},
            )
    if _LIST_LEGAL.search(text):
        return ToolCall("list_legal_documents", {})
    return None


@dataclass(frozen=True)
class ToolPlan:
    calls: list[ToolCall]
    context: ConversationMemory
    rank_spike_day: bool
    explain_top_rule: bool
    ranking_filters: dict[str, int]
    include_legal_sources: bool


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
    "get_legal_article": "Read the exact text of a legal article, clause or point from the corpus.",
    "search_legal_articles": "Search the checked-in legal corpus for a topic.",
    "list_legal_documents": "List the documents in the checked-in legal corpus.",
    "search_banking_web": "Search public Internet sources for general banking or AML information not stored locally.",
}


def select_tool(
    llm: LLMClient, category: str, pending: list[ToolCall], catalog: RoutingCatalog
) -> ToolCall:
    if len(pending) == 1:
        return pending.pop()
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
                        if call.name
                        in {
                            "lookup_banking_term",
                            "get_legal_article",
                            "search_legal_articles",
                        }
                        or (
                            call.name == "get_aml_rule_detail"
                            and call.arguments["rule_id"] not in catalog.rule_ids
                        )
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
    query: str,
    last_days: Mapping[CalendarMode, date],
    memory: ConversationMemory,
    catalog: RoutingCatalog,
    first_file_day: date | None = None,
) -> tuple[str, CalendarMode, list[date]]:
    text = _normalize(query)
    dates = []
    for value in _DATES.findall(text):
        dates.append(date.fromisoformat(value))
    calendar: CalendarMode = "business"
    file_last = last_days["file"]
    business_last = last_days["business"]
    use_file = re.search(r"\b(?:lich file|file calendar|file dates?)\b", text)
    use_business = re.search(
        r"\b(?:lich nghiep vu|business calendar|business dates?)\b", text
    )
    if use_file:
        calendar = "file"
    elif dates and not use_business:
        first, last = min(dates), max(dates)
        in_source_year = first.year == file_last.year != business_last.year
        file_window_only = False
        if first_file_day:
            business_first = first_file_day + (business_last - file_last)
            file_window_only = (
                first_file_day <= first <= last <= file_last
                and not business_first <= first <= last <= business_last
            )
        if in_source_year or file_window_only:
            calendar = "file"
    if (
        _RULE_FOLLOWUP.fullmatch(text.rstrip("?.!"))
        and memory.rule_id is not None
        and memory.rule_id in catalog.rule_ids
    ):
        text = f"giai thich luat aml {memory.rule_id.lower()}"
        calendar = memory.calendar_mode
    elif re.search(r"\b(?:giai doan do|cung ky|same period|same date range)\b", text):
        if not dates and memory.start_date and memory.end_date:
            dates = [memory.start_date, memory.end_date]
            calendar = memory.calendar_mode
    return text, calendar, dates


def plan_tools(
    text: str,
    category: str,
    calendar: CalendarMode,
    dates: list[date],
    last_day: date,
    catalog: RoutingCatalog,
    *,
    original_query: str = "",
    legal_call: ToolCall | None = None,
) -> ToolPlan:
    end = max(dates, default=last_day)
    start = min(dates, default=end)
    span = re.search(r"\b(\d{1,3}) (?:ngay|days)\b", text)
    trend = category == "ALLOWED_TREND_ANALYSIS" or bool(
        _TREND.search(text) or _SPIKE.search(text)
    )
    if not dates:
        compare_yesterday = trend and re.search(
            r"\b(?:so voi hom qua|compared? (?:with|to) yesterday|day over day)\b", text
        )
        if not compare_yesterday and re.search(r"\b(?:hom qua|yesterday)\b", text):
            end -= timedelta(days=1)
        days = (
            max(1, int(span[1]))
            if span
            else (2 if compare_yesterday else 7 if trend else 1)
        )
        start = end - timedelta(days=days - 1)
    params = {
        "calendar_mode": calendar,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    }
    if legal_call:
        return ToolPlan(
            [legal_call],
            ConversationMemory(calendar_mode=calendar, start_date=start, end_date=end),
            rank_spike_day=False,
            explain_top_rule=False,
            ranking_filters={},
            include_legal_sources=False,
        )
    rule_ids = [code for code in catalog.rule_ids if _mentioned(text, code)][:2]
    listing = bool(_LIST_RULES.search(text) and not _RANK.search(text))
    if listing:
        rule_ids = []
    elif explicit_rule := _EXPLICIT_RULE.search(text):
        token = explicit_rule[1]
        code = token.upper()
        if code not in rule_ids and (
            re.search(r"[_0-9-]", token)
            or re.search(rf"(?<![\w-]){re.escape(code)}(?![\w-])", original_query)
        ):
            rule_ids.append(code)
    explain = bool(_EXPLAIN.search(text))
    rule_detail = bool(rule_ids) and (
        explain or _RULE_QUESTION.search(text) or category == "ALLOWED_RULE_EXPLANATION"
    )
    mentions_rule = bool(re.search(r"\b(?:luat|quy chuan|rules?|ma ly do)\b", text))
    ranking = bool(_RANK.search(text)) and mentions_rule
    rank_spike_day = (
        bool(_SPIKE.search(text)) and mentions_rule and explain and not rule_ids
    )
    top_k = _TOP_K.search(text)
    requested_top = int(top_k[1]) if top_k else 0
    ranking_filters = (
        {"top_k": min(requested_top, TOP_K_RULES_MAX)} if requested_top else {}
    )
    channel = bool(_CHANNEL.search(text))
    currency_group = bool(_CURRENCY.search(text))
    bitcoin_channel = bool(
        re.search(
            r"\b(?:kenh|via|through|(?:payment[_ ])?(?:channel|format)) bitcoin\b|"
            r"\bbitcoin (?:channel|payment format)\b",
            text,
        )
    )
    bitcoin_currency = bool(
        re.search(
            r"\b(?:tien te|nguyen te|bang|in|currency) bitcoin\b|"
            r"\bbitcoin (?:currency|la tien te)\b",
            text,
        )
    )
    calls: list[ToolCall] = []
    if trend and (not ranking or _TREND.search(text) or rank_spike_day):
        arguments = {**params}
        if rule_ids and rule_ids[0] in get_args(VelocityRule):
            arguments.update(group_by="velocity_rule", rule_id=rule_ids[0])
        elif channel:
            arguments["group_by"] = "payment_format"
        elif currency_group:
            arguments["group_by"] = "currency"
        calls.append(ToolCall("get_aml_trends", arguments))
    if ranking and not rank_spike_day:
        calls.append(ToolCall("get_top_flagged_rules", {**params, **ranking_filters}))
    if (category == "ALLOWED_DAILY_SUMMARY" and not trend and not ranking) or (
        _SUMMARY.search(text) and category != "ALLOWED_DRIFT_NETWORK_MONITORING"
    ):
        summary = {**params}
        for payment in get_args(PaymentFormat):
            if payment == "Bitcoin" and not bitcoin_channel:
                continue
            if _mentioned(text, payment):
                summary["payment_format"] = payment
                break
        statuses = [
            status
            for status, pattern in _REVIEW_STATUS.items()
            if re.search(rf"\b(?:{pattern})\b", text)
        ]
        currencies = [
            currency
            for currency in catalog.currencies
            if _mentioned(text, currency)
            and (currency != "Bitcoin" or bitcoin_currency)
        ]
        if len(statuses) == 1:
            summary["review_status"] = statuses[0]
        if len(currencies) == 1:
            summary["currency"] = currencies[0]
        calls.append(ToolCall("get_aml_summary", summary))
    if category == "ALLOWED_CHANNEL_CURRENCY":
        breakdown: dict[str, Any] = {**params}
        if channel or currency_group:
            breakdown["breakdown_by"] = (
                "both"
                if channel and currency_group
                else "payment_format"
                if channel
                else "currency"
            )
        if requested_top:
            breakdown["top_k"] = min(requested_top, TOP_K_BREAKDOWN_MAX)
        calls.append(ToolCall("get_channel_and_currency_breakdown", breakdown))
    if (
        category == "ALLOWED_DRIFT_NETWORK_MONITORING"
        and not ranking
        and not rule_detail
    ):
        calls.append(ToolCall("get_aml_drift_and_network_overview", params))
    if listing:
        calls.append(ToolCall("list_aml_rules", {}))
    if rule_detail:
        calls.extend(
            ToolCall("get_aml_rule_detail", {"rule_id": code}) for code in rule_ids
        )
    if (
        category == "ALLOWED_BANKING_AML_KNOWLEDGE"
        and not rule_detail
        and not listing
        and not rank_spike_day
    ):
        if find_glossary_term(text, catalog) is not None or _EXPLAIN.search(text):
            calls.append(
                ToolCall(
                    "lookup_banking_term", {"term": _glossary_keyword(text, catalog)}
                )
            )
        else:
            web_query = (original_query or text).strip()[:200]
            if len(web_query) >= 2:
                calls.append(ToolCall("search_banking_web", {"query": web_query}))
    if not calls:
        calls.append(ToolCall("list_aml_rules", {}))
    return ToolPlan(
        calls=calls,
        context=ConversationMemory(
            calendar_mode=calendar, start_date=start, end_date=end
        ),
        rank_spike_day=rank_spike_day,
        ranking_filters=ranking_filters,
        include_legal_sources=bool(_LEGAL_BASIS.search(text)),
        explain_top_rule=(ranking and explain and not rule_ids) or rank_spike_day,
    )
