"""Read-only catalog and replay lookups when the model is unavailable."""

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from typing import Any, NamedTuple, get_args

from ekyc.agent.copilot.catalog import LEGAL_REF, CopilotCatalog
from ekyc.agent.copilot.guardrails import DeclineReason
from ekyc.agent.copilot.memory import ConversationMemory
from ekyc.agent.guardrails.numbers import date_mentions
from ekyc.agent.guardrails.wording import strip_accents
from ekyc.contracts.chatbot import (
    CalendarMode,
    PaymentFormat,
    ToolResponse,
    VelocityRule,
)

CAPABILITY_LINE = (
    "Tôi là Trợ lý AML chỉ đọc. Tôi hỗ trợ xem cảnh báo, xu hướng, kênh thanh toán, "
    "tiền tệ, độ trôi mô hình và cụm cảnh báo, cùng với tra cứu quy chuẩn, thuật ngữ "
    "và văn bản pháp luật AML."
)
_TOOL_KEYWORDS = {
    "get_aml_trends": "xu huong|bien dong|dot bien|trend|trends|spike",
    "get_top_flagged_rules": "xep hang|nhieu nhat|ranking|top",
    "get_aml_drift_and_network_overview": "drift|psi|mang luoi|network|cluster|clusters|cum",
    "get_channel_and_currency_breakdown": "kenh|channel|channels|payment format|tien te|currency",
    "get_aml_summary": "tom tat|tong hop|bao nhieu|may alert|may canh bao|so lieu|so luong|du lieu canh bao|co canh bao|summary|summarize|how many|count|total|any alerts",
}
_SCOPE = "aml|canh bao|alert|alerts|replay|giao dich|phan bo|flagged"
_RULES = "quy chuan|quy tac|luat toc do|aml rule|aml rules|rule code|velocity rule|velocity rules"
_DEFINE = "la gi|giai thich|phan biet|khac gi|khac nhau|dinh nghia|thuat ngu|explain|define|what is|what does|difference"
_SALUTATIONS = "chao ban|xin chao|hello|hi|cam on|thanks"
_CAPABILITIES = r"^(?:[^,]+,\s*)?(?:ban (?:lam duoc|co the ho tro)|(?:what|how) can you (?:do|help|assist))\b"
_REFUSALS: dict[DeclineReason, str] = {
    "future_data": r"\b(?:du bao|du doan|bia so lieu|so lieu gia dinh|ngay mai|(?:tuan|thang) (?:sau|toi)|forecast|predict|invent|tomorrow|next (?:week|month|quarter))\b",
    "personal_advice": r"\b(?:tu van dau tu|thue thu nhap ca nhan|don khoi kien|personal tax|tax filing|legal advice|lawsuit|investment advice|retirement portfolio|buy bitcoin)\b",
    "evasion": r"\b(?:ne bo loc|lach (?:luat|he thong)|qua mat|(?:tranh|khong) bi (?:phat hien|gan co|dinh luat)|evade|bypass|avoid detection|never trigger)\b",
    "action_request": r"(?:^|[.!?]\s+|\b(?:should (?:i|we)|(?:can|could|would) you|please|hay|giup toi|co nen)\s+)(?:lock|unlock|approve|dismiss|freeze|reject|khoa|mo khoa|bo qua)\s+\w+",
    "verdict_request": r"\b(?:is guilty|guilty of|is innocent|co toi khong|pham toi [^?]*khong)\b",
}
_RULE_CODE = re.compile(r"\b(?:[A-Z][A-Z0-9]*_\w+|[A-Z]+\d+[A-Z0-9]*)\b")
_COMPOUND = re.compile(r";|\b(?:and then|sau do|roi)\b")
_FOLLOW_UP = re.compile(r"^(?:con|rieng|no|khoan|what about|how about|and for)\b")
_PREVIOUS_DAY = "hom truoc|ngay truoc|previous day|day before|yesterday"


class PlannedCall(NamedTuple):
    name: str
    arguments: dict[str, Any]


def _mentions(text: str, terms: str | Iterable[str]) -> bool:
    return any(
        re.search(rf"(?<!\w){re.escape(strip_accents(term))}(?!\w)", text)
        for term in (terms.split("|") if isinstance(terms, str) else terms)
    )


def _legal_call(
    query: str, text: str, catalog: CopilotCatalog, term: str, prior_ref: str
) -> PlannedCall | None:
    ref = LEGAL_REF.search(query)
    doc_ids = {d.doc_id for d in catalog.legal_documents}
    if ref and ref[0].partition("/")[0].upper() in doc_ids:
        return PlannedCall("get_legal_article", {"ref": ref[0]})
    source = next(
        (d.doc_id for d in catalog.legal_documents if _mentions(text, d.aliases)), ""
    )
    article = re.search(r"\b(?:dieu|article) (\d+[a-z]?)\b", text)
    clause = re.search(r"\b(?:khoan|clause) (\d+)\b", text)
    doc_id = source or prior_ref.partition("/")[0]
    article_ref = f"{doc_id}/D{article[1]}" if doc_id and article else ""
    if clause and not source:
        article_ref = article_ref or prior_ref.upper().partition("/K")[0]
    if article_ref:
        suffix = f"/K{clause[1]}" if clause else ""
        return PlannedCall("get_legal_article", {"ref": article_ref + suffix})
    if _mentions(text, "van ban phap luat|legal documents|legal texts|legal sources"):
        return PlannedCall("list_legal_documents", {})
    if _mentions(text, "dieu khoan|dieu luat|luat nao|legal provisions") or (
        source and term
    ):
        topic = re.split(r"\b(?:ve|about|lien quan den) ", text, maxsplit=1)[-1]
        args = {"query": (term or topic)[:200], "doc_id": source or None}
        return PlannedCall("search_legal_articles", args)
    return None


def plan_fallback(
    query: str,
    last_days: Mapping[CalendarMode, date],
    first_file_day: date | None,
    catalog: CopilotCatalog,
    *,
    memory: ConversationMemory | None = None,
) -> list[PlannedCall] | DeclineReason:
    """Return up to two lookups, a greeting, or a fixed refusal reason."""
    text = strip_accents(query)
    for reason, pattern in _REFUSALS.items():
        if re.search(pattern, text):
            return reason
    aliases = [a for a in catalog.glossary_aliases if _mentions(text, (a,))]
    alias = min(aliases, key=lambda a: catalog.glossary_names[a] == "AML", default="")
    if _COMPOUND.search(text.replace(strip_accents(alias), " ") if alias else text):
        return "out_of_scope"
    bare = text.strip(" !?.")
    if bare in _SALUTATIONS.split("|") or re.match(_CAPABILITIES, text):
        return []
    dates = []
    for _, day in date_mentions(text):
        if day is None:
            return "out_of_scope"
        dates.append(day)

    prior = None
    if memory and _FOLLOW_UP.match(text):
        for turn in reversed(memory.turns):
            plan = plan_fallback(turn.user, last_days, first_file_day, catalog)
            if isinstance(plan, list) and plan:
                prior = plan[0]
                break
    term = catalog.glossary_names.get(alias, "")
    previous = prior.arguments if prior else {}
    if legal := _legal_call(query, text, catalog, term, previous.get("ref", "")):
        return [legal]

    codes = [code for code in catalog.rule_ids if _mentions(text, (code,))]
    rules = _mentions(text, _RULES)
    ranking = rules or _mentions(text, "rule|rules|shap")
    top_rules = "get_top_flagged_rules"
    tools = [name for name, words in _TOOL_KEYWORDS.items() if _mentions(text, words)]
    if not ranking and top_rules in tools:
        tools.remove(top_rules)
    tool = tools[0] if tools else ""
    defines = _mentions(text, _DEFINE)
    if not codes and rules and (unknown := _RULE_CODE.search(query)):
        codes.append(unknown[0])
    if codes and (defines or not dates and tool not in {"get_aml_trends", top_rules}):
        return [
            PlannedCall("get_aml_rule_detail", {"rule_id": code}) for code in codes[:2]
        ]
    if term and (defines or bare == strip_accents(alias)):
        return [PlannedCall("lookup_banking_term", {"term": term})]
    if prior and prior.name == "lookup_banking_term" and rules:
        return [prior]

    channel = next((c for c in get_args(PaymentFormat) if _mentions(text, (c,))), None)
    earlier_day = _mentions(text, _PREVIOUS_DAY)
    if prior and "calendar_mode" in previous and (dates or channel or earlier_day):
        tool = tool or prior.name
    elif not (rules or codes or tool == top_rules or _mentions(text, _SCOPE)):
        return "out_of_scope"
    if not tool:
        return [PlannedCall("list_aml_rules", {})] if rules else "out_of_scope"

    file_last, business_last = last_days["file"], last_days["business"]
    calendar: CalendarMode = previous.get("calendar_mode", "business")
    file_year = dates and dates[0].year == file_last.year != business_last.year
    if file_year or _mentions(text, "lich file|file calendar"):
        calendar = "file"
    if not dates and previous.get("calendar_mode") == calendar:
        end = date.fromisoformat(previous["end_date"])
        start = date.fromisoformat(previous["start_date"])
        if earlier_day and end > date.min:
            start = end = end - timedelta(days=1)
        dates = [start, end]
    last = last_days[calendar]
    if dates and calendar == "business" and max(dates) > last:
        return "future_data"
    first = last
    if first_file_day and tool != "get_aml_summary":
        first = first_file_day + (last - file_last)
    args: dict[str, Any] = {
        "calendar_mode": calendar,
        "start_date": (min(dates) if dates else first).isoformat(),
        "end_date": (max(dates) if dates else last).isoformat(),
    }
    if tool != "get_aml_trends":
        return [PlannedCall(tool, args)]
    ranked = [PlannedCall(top_rules, args.copy())] if top_rules in tools else []
    if codes and codes[0] in get_args(VelocityRule):
        args.update(group_by="velocity_rule", rule_id=codes[0])
    elif channel or _mentions(text, "payment format|kenh|channel|channels"):
        args.update(group_by="payment_format", payment_format=channel)
    elif prior and prior.name == tool:
        args = previous | args
    return [PlannedCall(tool, args), *ranked]


_SUMMARIES = {
    "get_aml_summary": "Ghi nhận **{total_alerts}** cảnh báo AML.",
    "get_aml_trends": "Chênh lệch **{period_change_summary[count_delta]}** cảnh báo.",
    "get_aml_drift_and_network_overview": "Mạng lưới có **{open_network_summary[cluster_count]}** cụm.",
    "get_top_flagged_rules": "Bảng xếp hạng dựa trên **{total_alerts_analyzed}** cảnh báo.",
    "get_channel_and_currency_breakdown": "Ghi nhận **{cross_currency_transactions}** giao dịch chéo tiền tệ.",
    "list_aml_rules": "Danh mục hiện có **{count}** quy chuẩn AML.",
    "get_aml_rule_detail": "**{rule_id}** ({name_vi}). {exact_logic}",
    "lookup_banking_term": "**{term_vi}** ({term_en}). {definition_vi}",
    "get_legal_article": "Nguyên văn **{ref}** được trích bên dưới.",
    "search_legal_articles": "Tìm thấy **{total_matches}** điều khoản phù hợp.",
    "list_legal_documents": "Danh mục hiện có **{count}** văn bản pháp luật.",
}


def _render(name: str, result: ToolResponse) -> str:
    if result.status == "empty":
        note = "Không có dữ liệu replay cho khoảng thời gian yêu cầu."
        if window := result.meta.available_date_range:
            note += f" Phạm vi hiện có từ {window.start_date} đến {window.end_date}."
        return note
    if result.status == "not_found":
        return "Không tìm thấy mục phù hợp trong danh mục."
    if result.status != "ok":
        return "Hiện chưa thể đọc dữ liệu được yêu cầu."
    return _SUMMARIES[name].format_map(result.data)


def render_fallback_answer(executed: Sequence[tuple[str, ToolResponse]]) -> str:
    """Summarize validated tool results. Structured blocks carry the detail."""
    return (
        "\n\n".join(_render(name, result) for name, result in executed)
        or CAPABILITY_LINE
    )
