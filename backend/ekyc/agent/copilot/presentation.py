"""Render only facts present in the guardrail projection."""

from collections.abc import Sequence
from html import unescape
from typing import Literal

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
}
_TABLES = {
    "get_aml_trends": (
        "series",
        {
            "date": "Ngày",
            "dimension_value": "Nhóm",
            "alert_count": "Cảnh báo",
            "alert_count_delta_pct_vs_prev_day": "Thay đổi so với ngày trước",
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
            "flagged_transaction_count": "Giao dịch bị gắn cờ",
            "flagged_volume_usd_estimate_fx_v1": "USD ước tính (fx_v1)",
        },
    ),
}


def _table(name: str, facts: dict[str, str]) -> ChatStructuredTable | None:
    if name not in _TABLES:
        return None
    collection, labels = _TABLES[name]
    rows: dict[str, dict[str, str | int | float | bool | None]] = {}
    for path, value in facts.items():
        row, _, field = path.partition(".")
        if row.startswith(f"{collection}[") and field in labels:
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


def present(
    lines: list[str], calls: Sequence[ChatToolCall], sources: list[str]
) -> tuple[str, ChatStructuredTable | None, list[ChatCitation]]:
    table = None
    bullets = []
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
        # Include high-level totals and change summaries before repeating row facts.
        group.sort(key=lambda line: line.split("`: ", 1)[0].count("["))
        bullets.extend(group[:20])
        source_type: Literal["db_analytics", "aml_rule", "banking_glossary"] = (
            "db_analytics"
        )
        source_id = f"{call.name}[{index}]"
        source = sources[index]
        if call.name in {"get_aml_rule_detail", "list_aml_rules"}:
            source_type = "aml_rule"
            source_id = facts.get("rule_id", source_id)
        elif call.name == "lookup_banking_term":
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
    return "\n".join(bullets), table, citations
