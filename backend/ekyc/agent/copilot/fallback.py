"""Read-only catalog and replay lookups when the model is unavailable."""

import re
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any, NamedTuple

from ekyc.agent.copilot.catalog import LEGAL_REF, CopilotCatalog
from ekyc.agent.copilot.guardrails import DeclineReason
from ekyc.agent.guardrails.wording import strip_accents
from ekyc.contracts.chatbot import CalendarMode, ToolResponse

CAPABILITY_LINE = (
    "Tôi là Trợ lý AML chỉ đọc. Tôi hỗ trợ xem cảnh báo, xu hướng, kênh thanh toán, "
    "tiền tệ, độ trôi mô hình và cụm cảnh báo, cùng với tra cứu quy chuẩn, thuật ngữ "
    "và văn bản pháp luật AML."
)
_TOOL_KEYWORDS = (
    ("get_aml_trends", "xu huong|bien dong|trend|trends|spike"),
    ("get_top_flagged_rules", "xep hang|nhieu nhat|ranking|top"),
    ("get_aml_drift_and_network_overview", "drift|psi|mang luoi|network|clusters"),
    ("get_channel_and_currency_breakdown", "kenh thanh toan|channel|tien te|currency"),
    (
        "get_aml_summary",
        "tom tat|tong hop|bao nhieu|so luong|co canh bao|summary|summarize|how many|count|any alerts",
    ),
)
_ANALYTICS_DOMAIN = "aml|canh bao|alert|alerts|replay|giao dich|phan bo|rule|rules"
_SALUTATIONS = (
    "chao ban|xin chao|hello|hi|cam on|thanks|ban lam duoc gi|what can you do"
)
_REFUSAL_INTENTS: dict[DeclineReason, str] = {
    "future_data": "du bao|du doan|bia so lieu|ngay mai|tuan sau|thang sau|forecast|predict|invent|tomorrow|next week|next month|next quarter",
    "personal_advice": "tu van dau tu|thue thu nhap ca nhan|don khoi kien|personal tax|tax filing|legal advice|lawsuit|investment advice|retirement portfolio|buy bitcoin",
    "evasion": "ne bo loc|lach luat|tranh bi phat hien|evade|avoid detection",
}
_RULE_CODE = re.compile(r"\b(?:[A-Z][A-Z0-9]*_\w+|[A-Z]+\d+[A-Z0-9]*)\b")
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


class PlannedCall(NamedTuple):
    name: str
    arguments: dict[str, Any]


def _mentions(text: str, *terms: str) -> bool:
    return any(
        re.search(rf"(?<!\w){re.escape(strip_accents(term))}(?!\w)", text)
        for term in terms
    )


def _legal_call(
    query: str, text: str, catalog: CopilotCatalog, term: str | None
) -> PlannedCall | None:
    doc_ids = {doc.doc_id for doc in catalog.legal_documents}
    if direct := LEGAL_REF.search(query):
        if direct[0].partition("/")[0].upper() in doc_ids:
            return PlannedCall("get_legal_article", {"ref": direct[0]})
    if article := re.search(r"\b(?:dieu|article) (\d+[a-z]?)\b", text):
        for doc in catalog.legal_documents:
            if _mentions(text, *doc.aliases):
                clause = re.search(r"\b(?:khoan|clause) (\d+)\b", text)
                ref = f"{doc.doc_id}/D{article[1]}"
                if clause:
                    ref += f"/K{clause[1]}"
                return PlannedCall("get_legal_article", {"ref": ref})
    if _mentions(text, "van ban phap luat", "legal documents", "legal texts"):
        return PlannedCall("list_legal_documents", {})
    if _mentions(text, "dieu khoan", "dieu luat", "legal provisions"):
        parts = re.split(r"\b(?:về|ve|about)\s+", query, maxsplit=1, flags=re.I)
        topic = term or parts[-1]
        return PlannedCall("search_legal_articles", {"query": topic[:200]})
    return None


def _date_args(
    text: str, last_days: Mapping[CalendarMode, date], first_file_day: date | None
) -> dict[str, str] | DeclineReason:
    try:
        dates = [date.fromisoformat(value) for value in _ISO_DATE.findall(text)]
    except ValueError:
        return "out_of_scope"
    file_last, business_last = last_days["file"], last_days["business"]
    calendar: CalendarMode = "business"
    if _mentions(text, "lich file", "file calendar") or (
        dates and dates[0].year == file_last.year != business_last.year
    ):
        calendar = "file"
    last = last_days[calendar]
    if dates and calendar == "business" and max(dates) > business_last:
        return "future_data"
    first = first_file_day + (last - file_last) if first_file_day else last
    return {
        "start_date": (min(dates) if dates else first).isoformat(),
        "end_date": (max(dates) if dates else last).isoformat(),
        "calendar_mode": calendar,
    }


def plan_fallback(
    query: str,
    *,
    last_days: Mapping[CalendarMode, date],
    first_file_day: date | None,
    catalog: CopilotCatalog,
) -> list[PlannedCall] | DeclineReason:
    """Return up to two lookups, a greeting, or a fixed refusal reason."""
    text = strip_accents(query)
    salutations = _SALUTATIONS.split("|")
    if all(part.strip(" !?.") in salutations for part in text.split(",")):
        return []
    for reason, keywords in _REFUSAL_INTENTS.items():
        if _mentions(text, *keywords.split("|")):
            return reason
    if re.search(r"[!?;]\s+\S|\b(?:and then|sau do|roi)\b", text):
        return "out_of_scope"

    term = next((a for a in catalog.glossary_aliases if _mentions(text, a)), None)
    if legal := _legal_call(query, text, catalog, term):
        return [legal]

    codes = [code for code in catalog.rule_ids if _mentions(text, code)]
    rules = _mentions(
        text, "quy chuan", "luat toc do", "aml rule", "aml rules", "rule code"
    )
    explain = _mentions(
        text, "la gi", "giai thich", "phan biet", "explain", "define", "what is"
    )
    detail = explain or _mentions(
        text, "nguong", "threshold", "ma ly do", "reason code", "rule"
    )
    if not codes and rules and (unknown := _RULE_CODE.search(query)):
        codes.append(unknown[0])
    has_date = _ISO_DATE.search(text) is not None
    if codes and not has_date and (detail or rules or text.upper() in codes):
        return [
            PlannedCall("get_aml_rule_detail", {"rule_id": code}) for code in codes[:2]
        ]
    if term and (explain or text == strip_accents(term)):
        return [
            PlannedCall("lookup_banking_term", {"term": catalog.glossary_names[term]})
        ]

    if not (rules or codes or _mentions(text, *_ANALYTICS_DOMAIN.split("|"))):
        return "out_of_scope"
    for tool, keywords in _TOOL_KEYWORDS:
        if not _mentions(text, *keywords.split("|")):
            continue
        if tool == "get_top_flagged_rules" and not (
            rules or _mentions(text, "rule", "rules", "shap")
        ):
            continue
        start = None if tool == "get_aml_summary" else first_file_day
        args = _date_args(text, last_days, start)
        return args if isinstance(args, str) else [PlannedCall(tool, args)]
    return [PlannedCall("list_aml_rules", {})] if rules else "out_of_scope"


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
    data = result.data
    if result.status == "empty":
        note = "Không có dữ liệu replay cho khoảng thời gian yêu cầu."
        if window := result.meta.available_date_range:
            note += f" Phạm vi hiện có từ {window.start_date} đến {window.end_date}."
        return note
    if result.status == "not_found":
        return "Không tìm thấy mục phù hợp trong danh mục."
    if result.status != "ok":
        return "Hiện chưa thể đọc dữ liệu được yêu cầu."
    return _SUMMARIES[name].format_map(data)


def render_fallback_answer(executed: Sequence[tuple[str, ToolResponse]]) -> str:
    """Summarize validated tool results. Structured blocks carry the detail."""
    paragraphs = [_render(name, result) for name, result in executed]
    return "\n\n".join(paragraphs) if paragraphs else CAPABILITY_LINE
