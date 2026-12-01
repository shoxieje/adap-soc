"""Render only facts present in the guardrail projection."""

import re
from collections.abc import Sequence
from html import unescape
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from ekyc.agent.copilot.evidence import contains_pii
from ekyc.contracts.chatbot_api import (
    ChatCitation,
    ChatStructuredTable,
    ChatTableColumn,
    ChatToolCall,
)

_LABELS = {
    "get_aml_summary": "Tổng hợp cảnh báo AML",
    "get_aml_trends": "Xu hướng cảnh báo AML",
    "get_top_flagged_rules": "Quy chuẩn xuất hiện nhiều nhất",
    "get_channel_and_currency_breakdown": "Phân bổ theo kênh và tiền tệ",
    "get_aml_drift_and_network_overview": "Drift và mạng lưới cảnh báo AML",
    "list_aml_rules": "Danh mục quy chuẩn AML",
    "get_aml_rule_detail": "Chi tiết quy chuẩn AML",
    "lookup_banking_term": "Từ điển nghiệp vụ AML",
    "search_banking_web": "Tra cứu thông tin ngân hàng trên Internet",
}
_TABLES = {
    "trend_counts": (
        "series",
        {
            "date": "Ngày",
            "dimension_value": "Nhóm",
            "alert_count": "Cảnh báo",
            "alert_count_delta_pct_vs_prev_day": "Thay đổi so với ngày trước",
        },
    ),
    "trend_groups": (
        "series",
        {
            "date": "Ngày",
            "dimension_value": "Nhóm",
            "alerts_touching_count": "Cảnh báo liên quan",
            "alerts_touching_delta_pct_vs_prev_day": "Thay đổi so với ngày trước",
        },
    ),
    "get_top_flagged_rules": (
        "velocity_rules_ranking",
        {
            "rule_id": "Mã quy chuẩn",
            "alert_count": "Cảnh báo",
            "share_of_alerts_pct": "Tỷ lệ cảnh báo",
        },
    ),
    "get_channel_and_currency_breakdown": (
        "by_payment_format",
        {
            "payment_format": "Kênh thanh toán",
            "alerts_touching_count": "Cảnh báo liên quan",
            "flagged_transaction_count": "Giao dịch bị gắn cờ",
            "flagged_volume_usd_estimate_fx_v1": "USD ước tính (fx_v1)",
        },
    ),
    "currency_breakdown": (
        "by_currency",
        {
            "currency": "Tiền tệ",
            "flagged_transaction_count": "Giao dịch bị gắn cờ",
            "total_amount_paid_exact": "Tổng theo nguyên tệ",
            "amount_usd_estimate_fx_v1": "USD ước tính (fx_v1)",
            "share_of_volume_pct": "Tỷ trọng giá trị",
        },
    ),
    "drift_days": (
        "drift_days",
        {
            "date": "Ngày",
            "txn_count": "Giao dịch",
            "alert_count": "Cảnh báo",
            "alert_rate_pct": "Tỷ lệ cảnh báo",
            "score_psi": "PSI",
            "flagged": "Có drift",
        },
    ),
    "network_clusters": (
        "open_network_summary.top_clusters",
        {
            "cluster_id": "Mã cụm",
            "alert_count": "Cảnh báo",
            "node_count": "Số nút",
            "edge_count": "Số cạnh",
            "max_score": "Điểm cao nhất",
            "total_amount_usd_estimate_fx_v1": "USD ước tính (fx_v1)",
        },
    ),
}


def _table(name: str, facts: dict[str, str]) -> ChatStructuredTable | None:
    table_name = name
    if name == "get_aml_trends":
        table_name = (
            "trend_groups"
            if "series[0].alerts_touching_count" in facts
            else "trend_counts"
        )
    elif (
        name == "get_channel_and_currency_breakdown"
        and "by_payment_format[0].payment_format" not in facts
    ):
        table_name = "currency_breakdown"
    elif name == "get_aml_drift_and_network_overview":
        table_name = (
            "drift_days" if "drift_days[0].date" in facts else "network_clusters"
        )
    if table_name not in _TABLES:
        return None
    collection, labels = _TABLES[table_name]
    rows: dict[str, dict[str, str | int | float | bool | None]] = {}
    for path, value in facts.items():
        row, _, field = path.rpartition(".")
        if row.startswith(f"{collection}[") and row.endswith("]") and field in labels:
            rows.setdefault(row, {})[field] = value
    if not rows:
        return None
    return ChatStructuredTable(
        title=_LABELS[name],
        columns=[
            ChatTableColumn(key=key, label=label) for key, label in labels.items()
        ],
        rows=list(rows.values())[:50],
    )


class CopilotSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(min_length=1, max_length=2000)


def _first_sentence(text: str) -> str:
    return re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0].rstrip(".!?") + "."


def _summarize(name: str, facts: dict[str, str]) -> tuple[str, str]:
    def quote(field: str) -> str:
        value = facts[field]
        match = re.fullmatch(r"([+-]?)([0-9]+)(\.[0-9]+)?(%)?", value)
        if match:
            sign, whole, fraction, unit = match.groups()
            grouped = f"{int(whole):,}".replace(",", " ")
            value = sign + grouped + (fraction or "") + (unit or "")
        return f"**{value}**"

    def metric(field: str, label: str) -> str:
        return f"{label} {quote(field)}" if field in facts else ""

    def sentences(prefix: str, first: list[str], second: list[str]) -> tuple[str, str]:
        first = [phrase for phrase in first if phrase]
        second = [phrase for phrase in second if phrase]
        lead = prefix + ", ".join(first) + "." if first else _LABELS[name] + "."
        detail = ", ".join(second) if second else "Chi tiết có trong nguồn trích dẫn"
        return lead, detail[0].upper() + detail[1:] + "."

    if name == "get_aml_summary":
        start = facts.get("date_range.start_date")
        end = facts.get("date_range.end_date")
        period = f"Ngày {start}" if start == end else f"Từ {start} đến {end}"
        return sentences(
            f"{period} ghi nhận " if start and end else "Dữ liệu ghi nhận ",
            [
                metric("total_alerts", "số cảnh báo là"),
                metric("flagged_transaction_count", "số giao dịch bị gắn cờ là"),
                metric("alert_rate_pct", "tỷ lệ cảnh báo là"),
            ],
            [
                metric(
                    "flagged_volume_usd_estimate_fx_v1",
                    "tổng giá trị USD ước tính (fx_v1) là",
                ),
                metric("total_transactions_monitored", "số giao dịch được theo dõi là"),
            ],
        )
    if name == "get_aml_trends":
        return sentences(
            "Trong giai đoạn được phân tích, ",
            [
                metric(
                    "period_change_summary.count_delta", "chênh lệch số cảnh báo là"
                ),
                metric("period_change_summary.count_delta_pct", "mức thay đổi là"),
            ],
            [
                metric(
                    "period_change_summary.volume_delta_pct",
                    "mức thay đổi giá trị USD ước tính là",
                )
            ],
        )
    if name == "get_top_flagged_rules":
        rule = facts.get("velocity_rules_ranking[0].rule_id")
        return sentences(
            f"Quy chuẩn `{rule}` đứng đầu, " if rule else "Trong bảng xếp hạng, ",
            [
                metric(
                    "velocity_rules_ranking[0].alert_count",
                    "số cảnh báo theo quy chuẩn này là",
                )
            ]
            if rule
            else [metric("total_alerts_analyzed", "số cảnh báo được phân tích là")],
            [metric("total_alerts_analyzed", "tổng số cảnh báo được phân tích là")]
            if rule
            else [],
        )
    if name == "get_channel_and_currency_breakdown":
        return sentences(
            "Trong kỳ phân tích, ",
            [
                metric("total_flagged_transactions", "số giao dịch bị gắn cờ là"),
                metric("cross_currency_transactions", "số giao dịch chéo tiền tệ là"),
            ],
            [metric("cross_currency_share_pct", "tỷ lệ giao dịch chéo tiền tệ là")],
        )
    if name == "get_aml_drift_and_network_overview":
        return sentences(
            "Theo dữ liệu giám sát, ",
            [metric("psi_threshold", "ngưỡng PSI là")],
            [
                metric(
                    "open_network_summary.open_alerts_total", "số cảnh báo đang mở là"
                ),
                metric("open_network_summary.cluster_count", "số cụm là"),
            ],
        )
    if name == "list_aml_rules":
        return sentences(
            "Danh mục ",
            [
                metric("count", "có số quy chuẩn là"),
                metric("rules[0].name_vi", "mục đầu tiên là"),
            ],
            [],
        )
    if name == "get_aml_rule_detail":
        return (
            _first_sentence(facts.get("exact_logic", _LABELS[name])),
            _first_sentence(
                facts.get(
                    "reviewer_guidance", "Xem tài liệu quy chuẩn trong nguồn trích dẫn"
                )
            ),
        )
    if name == "search_banking_web":
        first_snippet = facts.get("results[0].snippet")
        if first_snippet:
            first_domain = facts.get("results[0].source_domain")
            lead_prefix = (
                f"Theo nguồn tra cứu Internet ({first_domain}), "
                if first_domain
                else "Theo nguồn tra cứu Internet, "
            )
            lead = f"{lead_prefix}{_first_sentence(first_snippet)}"
            second_snippet = facts.get("results[1].snippet")
            if second_snippet:
                second_domain = facts.get("results[1].source_domain")
                detail_prefix = (
                    f"Nguồn {second_domain} bổ sung: "
                    if second_domain
                    else "Thông tin bổ sung: "
                )
                detail = f"{detail_prefix}{_first_sentence(second_snippet)}"
            else:
                detail = "Xem chi tiết bài viết gốc trong mục nguồn trích dẫn."
            return lead, detail
        return (_LABELS[name] + ".", "Xem nguồn trích dẫn để đọc thêm.")
    return (
        _first_sentence(facts.get("definition_vi", _LABELS[name])),
        _first_sentence(
            facts.get("relevance_in_system", "Xem nguồn trích dẫn để đọc thêm")
        ),
    )


def _web_citations(facts: dict[str, str]) -> list[ChatCitation]:
    citations = []
    for path, url in facts.items():
        if not (path.startswith("results[") and path.endswith(".url")):
            continue
        if urlsplit(url).scheme != "https" or not urlsplit(url).netloc:
            continue
        row = path.removesuffix(".url")
        title = facts.get(f"{row}.title", row)
        domain = facts.get(f"{row}.source_domain", urlsplit(url).netloc)
        citations.append(
            ChatCitation(
                source_type="banking_glossary",
                source_id=domain,
                label=f"{title} ({domain})",
                reference=url,
            )
        )
    return citations


def _legal_citations(facts: dict[str, str]) -> list[ChatCitation]:
    citations = []
    for path, url in facts.items():
        if not (path.startswith("legal_refs[") and path.endswith(".url")):
            continue
        if urlsplit(url).scheme != "https" or not urlsplit(url).netloc:
            continue
        row = path.removesuffix(".url")
        label = " · ".join(
            facts[key]
            for field in ("title", "article", "effective_from")
            if (key := f"{row}.{field}") in facts
        )
        citations.append(
            ChatCitation(
                source_type="banking_glossary",
                source_id=facts.get(f"{row}.doc_number", row),
                label=label,
                reference=url,
            )
        )
    return citations


def present(
    lines: list[str], calls: Sequence[ChatToolCall], sources: list[str]
) -> tuple[str, ChatStructuredTable | None, list[ChatCitation]]:
    table = None
    summaries = []
    citations = []
    for index, call in enumerate(calls):
        prefix = f"- `{call.name}[{index}]."
        group = [line for line in lines if line.startswith(prefix)]
        if not group:
            continue
        facts = dict(line[len(prefix) :].split("`: ", 1) for line in group)
        facts = {
            path: unescape(value).replace(r"\_", "_") for path, value in facts.items()
        }
        table = table or _table(call.name, facts)
        summaries.append(_summarize(call.name, facts))
        source_type: Literal["db_analytics", "aml_rule", "banking_glossary"] = (
            "db_analytics"
        )
        source_id = f"{call.name}[{index}]"
        source = sources[index]
        if call.name in {"get_aml_rule_detail", "list_aml_rules"}:
            source_type = "aml_rule"
            source_id = facts.get("rule_id", source_id)
        elif call.name in {"lookup_banking_term", "search_banking_web"}:
            source_type = "banking_glossary"
            source_id = facts.get("term_id", source_id)
        citations.append(
            ChatCitation(
                source_type=source_type,
                source_id=source_id,
                label=_LABELS[call.name]
                + (" (mô phỏng)" if source.startswith("mock:") else ""),
                reference=call.name if contains_pii(source) else source,
            )
        )
        if call.name == "lookup_banking_term":
            citations.extend(_legal_citations(facts))
        elif call.name == "search_banking_web":
            citations.extend(_web_citations(facts))
    if not summaries:
        return "", table, citations
    headline, detail = summaries[0]
    if len(summaries) > 1:
        # Summaries for multi-tool questions keep one sentence per result.
        headline = " ".join(first for first, _ in summaries[:4])
        detail = ""
    return f"{headline} {detail}".strip(), table, citations
