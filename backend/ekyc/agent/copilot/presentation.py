"""Render only facts present in the guardrail projection."""

import re
from collections.abc import Mapping, Sequence
from html import unescape
from typing import Any, Literal, cast
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from ekyc.agent.copilot.evidence import contains_pii, unescape_markdown
from ekyc.contracts.chatbot import Category, ExternalReference, ReferenceKind, Role
from ekyc.contracts.chatbot_api import (
    ChatBlock,
    ChatCitation,
    ChatFollowup,
    ChatGlossaryBlock,
    ChatKeyValue,
    ChatKpiBlock,
    ChatKpiItem,
    ChatLegalBlock,
    ChatLegalEntry,
    ChatLegalRefItem,
    ChatRuleBlock,
    ChatSeriesBlock,
    ChatSeriesPoint,
    ChatTableBlock,
    ChatTableColumn,
    ChatToolCall,
    ColumnFormat,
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
    "get_legal_article": "Nguyên văn điều khoản",
    "search_legal_articles": "Điều khoản tìm được",
    "list_legal_documents": "Danh mục văn bản pháp lý",
}

_RIGHT_ALIGN: frozenset[ColumnFormat] = frozenset(
    {"int", "decimal", "pct", "usd", "score"}
)
_VALID_CATEGORIES: frozenset[str] = frozenset(
    {"policy", "velocity", "drift", "network", "model_reason"}
)
_VALID_ROLES: frozenset[str] = frozenset(
    {
        "alert_trigger",
        "error_flag",
        "feature_and_evidence",
        "monitoring_flag",
        "network_grouping",
        "shap_reason_code",
    }
)
_VALID_REF_KINDS: frozenset[str] = frozenset({"law", "wikipedia", "standard"})
_TREND_DIRECTION_VI = {
    "increasing": "Tăng",
    "decreasing": "Giảm",
    "stable": "Ổn định",
    "insufficient_points": "Chưa đủ điểm",
}


class CopilotSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(min_length=1, max_length=2000)


def _first_sentence(text: str) -> str:
    return re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0].rstrip(".!?") + "."


def _to_int(raw: str | None) -> int | None:
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _to_float(raw: str | None) -> float | None:
    if raw is None:
        return None
    cleaned = raw.removesuffix("%").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def _typed_cell(raw: str, fmt: ColumnFormat) -> str | int | float | bool:
    if fmt == "bool":
        return raw == "Có"
    if fmt == "int":
        val = _to_int(raw)
        return val if val is not None else raw
    if fmt in {"pct", "score"}:
        val_f = _to_float(raw)
        return val_f if val_f is not None else raw
    return raw


def _indexed_rows(
    facts: Mapping[str, str],
    collection: str,
    verbatim: Mapping[str, str] | None = None,
) -> list[dict[str, str]]:
    """Group `<collection>[i].<field>` paths into ordered row dicts, joining string arrays."""
    prefix = f"{collection}["
    grouped: dict[int, dict[str, Any]] = {}
    for path, raw in facts.items():
        if not path.startswith(prefix):
            continue
        rest = path[len(prefix) :]
        idx_str, sep, field = rest.partition("].")
        if not sep or not idx_str.isdigit():
            continue
        row = grouped.setdefault(int(idx_str), {})
        value = verbatim.get(path, raw) if verbatim else raw
        if "[" in field and field.endswith("]"):
            base, _, sub_idx_str = field[:-1].partition("[")
            if sub_idx_str.isdigit():
                items: dict[int, str] = row.setdefault(f"__list:{base}", {})
                items[int(sub_idx_str)] = value
                continue
        row[field] = value

    rows: list[dict[str, str]] = []
    for idx in sorted(grouped):
        raw_row = grouped[idx]
        clean_row: dict[str, str] = {}
        for k, v in raw_row.items():
            if k.startswith("__list:") and isinstance(v, dict):
                base = k.removeprefix("__list:")
                clean_row[base] = " · ".join(v[i] for i in sorted(v))
            elif isinstance(v, str):
                clean_row[k] = v
        rows.append(clean_row)
    return rows


def _string_list(facts: Mapping[str, str], prefix: str) -> list[str]:
    needle = f"{prefix}["
    found: dict[int, str] = {}
    for path, val in facts.items():
        if path.startswith(needle) and path.endswith("]"):
            idx_str = path[len(needle) : -1]
            if idx_str.isdigit():
                found[int(idx_str)] = val
    return [found[i] for i in sorted(found)]


def _build_table(
    title: str,
    raw_rows: Sequence[Mapping[str, str]],
    spec: Sequence[tuple[str, str, ColumnFormat]],
    *,
    subtitle: str | None = None,
    always_include: frozenset[str] = frozenset(),
) -> ChatTableBlock | None:
    if not raw_rows:
        return None
    present_keys = {k for r in raw_rows for k in r}
    active_spec = [
        (key, label, fmt)
        for key, label, fmt in spec
        if key in present_keys or key in always_include
    ]
    if not active_spec:
        return None
    columns = [
        ChatTableColumn(
            key=key,
            label=label,
            format=fmt,
            align="right" if fmt in _RIGHT_ALIGN else "left",
        )
        for key, label, fmt in active_spec
    ]
    typed_rows: list[dict[str, str | int | float | bool | None]] = []
    for row in raw_rows[:50]:
        out: dict[str, str | int | float | bool | None] = {}
        for key, _label, fmt in active_spec:
            val = row.get(key)
            out[key] = _typed_cell(val, fmt) if val is not None else None
        typed_rows.append(out)
    return ChatTableBlock(
        title=title, subtitle=subtitle, columns=columns, rows=typed_rows
    )


def _summary_blocks(facts: Mapping[str, str]) -> list[ChatBlock]:
    blocks: list[ChatBlock] = []
    items: list[ChatKpiItem] = []

    def add_int(
        field: str,
        label: str,
        note: str | None = None,
        tone: Literal["neutral", "green", "amber", "red"] = "neutral",
    ) -> None:
        v = _to_int(facts.get(field))
        if v is not None:
            items.append(
                ChatKpiItem(label=label, value=v, format="int", note=note, tone=tone)
            )

    add_int("total_transactions_monitored", "Giao dịch giám sát")
    alert_rate = facts.get("alert_rate_pct")
    add_int(
        "total_alerts",
        "Số cảnh báo",
        note=f"Tỷ lệ {alert_rate}" if alert_rate else None,
    )
    txn_rate = facts.get("flagged_txn_rate_pct")
    add_int(
        "flagged_transaction_count",
        "GD bị gắn cờ",
        note=f"Tỷ lệ {txn_rate}" if txn_rate else None,
    )
    add_int("unique_flagged_accounts", "Tài khoản gắn cờ")
    if usd := facts.get("flagged_volume_usd_estimate_fx_v1"):
        items.append(
            ChatKpiItem(
                label="Giá trị ước tính",
                value=usd,
                format="usd",
                note="fx_v1",
            )
        )
    if (avg := _to_float(facts.get("risk_score_stats.avg_score"))) is not None:
        notes: list[str] = []
        if max_s := facts.get("risk_score_stats.max_score"):
            notes.append(f"cao nhất {max_s}")
        if thresh := facts.get("risk_score_stats.active_threshold"):
            notes.append(f"ngưỡng {thresh}")
        items.append(
            ChatKpiItem(
                label="Điểm rủi ro TB",
                value=avg,
                format="score",
                note=" · ".join(notes) if notes else None,
            )
        )
    if (err_n := _to_int(facts.get("check_error_alerts"))) is not None:
        items.append(
            ChatKpiItem(
                label="Cảnh báo lỗi",
                value=err_n,
                format="int",
                tone="amber" if err_n > 0 else "neutral",
            )
        )
    if items:
        blocks.append(ChatKpiBlock(title="Tổng hợp cảnh báo AML", items=items))

    hitl: list[ChatKpiItem] = []
    hitl_specs: tuple[
        tuple[str, str, Literal["neutral", "green", "amber", "red"]], ...
    ] = (
        ("review_status_breakdown.open", "Đang mở", "neutral"),
        ("review_status_breakdown.in_review", "Đang thẩm định", "neutral"),
        ("review_status_breakdown.decided", "Đã quyết định", "neutral"),
        ("reviewer_outcome_breakdown.GREEN_dismiss", "Bỏ qua (Xanh)", "green"),
        ("reviewer_outcome_breakdown.AMBER_watch", "Theo dõi (Vàng)", "amber"),
        ("reviewer_outcome_breakdown.RED_lock", "Khoá tài khoản (Đỏ)", "red"),
    )
    for field, label, tone in hitl_specs:
        if (val := _to_int(facts.get(field))) is not None:
            hitl.append(
                ChatKpiItem(
                    label=label,
                    value=val,
                    format="int",
                    tone=tone,
                )
            )
    if hitl:
        blocks.append(ChatKpiBlock(title="Tiến độ thẩm định (HITL)", items=hitl))

    currency_rows = _indexed_rows(facts, "flagged_volume_by_currency")
    if tbl := _build_table(
        "Giá trị gắn cờ theo nguyên tệ",
        currency_rows,
        (
            ("currency", "Nguyên tệ", "text"),
            ("transaction_count", "GD gắn cờ", "int"),
            ("total_amount", "Tổng nguyên tệ", "decimal"),
            ("amount_usd_estimate_fx_v1", "USD ước tính (fx_v1)", "usd"),
        ),
    ):
        blocks.append(tbl)
    return blocks


def _trends_blocks(facts: Mapping[str, str]) -> list[ChatBlock]:
    blocks: list[ChatBlock] = []
    period_items: list[ChatKpiItem] = []
    if (delta := _to_int(facts.get("period_change_summary.count_delta"))) is not None:
        pct = _to_float(facts.get("period_change_summary.count_delta_pct"))
        period_items.append(
            ChatKpiItem(
                label="Chênh lệch cảnh báo",
                value=delta,
                format="int",
                delta_pct=pct,
            )
        )
    if (
        vol_pct := _to_float(facts.get("period_change_summary.volume_delta_pct"))
    ) is not None:
        period_items.append(
            ChatKpiItem(
                label="Thay đổi giá trị USD",
                value=vol_pct,
                format="pct",
            )
        )
    if direction := facts.get("period_change_summary.trend_direction"):
        period_items.append(
            ChatKpiItem(
                label="Xu hướng chung",
                value=_TREND_DIRECTION_VI.get(direction, direction),
                format="text",
            )
        )
    if period_items:
        blocks.append(ChatKpiBlock(title="Biến động trong kỳ", items=period_items))

    rows = _indexed_rows(facts, "series")
    if len(rows) >= 2:
        points: list[ChatSeriesPoint] = []
        for row in rows:
            val = _to_float(row.get("alert_count") or row.get("alerts_touching_count"))
            label = row.get("date")
            if val is None or not label:
                continue
            dim = row.get("dimension_value")
            delta_pct = _to_float(
                row.get("alert_count_delta_pct_vs_prev_day")
                or row.get("alerts_touching_delta_pct_vs_prev_day")
            )
            points.append(
                ChatSeriesPoint(
                    label=label,
                    value=val,
                    group=dim if dim and dim != "ALL" else None,
                    delta_pct=delta_pct,
                    flagged=row.get("drift_flagged") == "Có",
                )
            )
        if len(points) >= 2:
            blocks.append(
                ChatSeriesBlock(
                    title="Diễn biến số cảnh báo theo ngày",
                    metric_label="Số cảnh báo",
                    metric_format="int",
                    points=points,
                )
            )

    grouped = any(r.get("dimension_value", "ALL") != "ALL" for r in rows)
    spec: list[tuple[str, str, ColumnFormat]] = [("date", "Ngày", "date")]
    if grouped:
        spec.append(("dimension_value", "Nhóm", "text"))
    spec.extend(
        [
            ("alert_count", "Cảnh báo", "int"),
            ("alerts_touching_count", "Cảnh báo liên quan", "int"),
            ("flagged_transaction_count", "GD gắn cờ", "int"),
            ("alert_rate_pct", "Tỷ lệ cảnh báo", "pct"),
            ("flagged_volume_usd_estimate_fx_v1", "USD ước tính (fx_v1)", "usd"),
            ("score_psi", "PSI", "score"),
            ("alert_count_delta_pct_vs_prev_day", "Thay đổi vs ngày trước", "pct"),
            ("alerts_touching_delta_pct_vs_prev_day", "Thay đổi vs ngày trước", "pct"),
        ]
    )
    if tbl := _build_table("Chuỗi xu hướng cảnh báo AML", rows, spec):
        blocks.append(tbl)
    return blocks


def _top_rules_blocks(facts: Mapping[str, str]) -> list[ChatBlock]:
    blocks: list[ChatBlock] = []
    vel_rows = _indexed_rows(facts, "velocity_rules_ranking")
    if tbl := _build_table(
        "Luật tốc độ nổi bật",
        vel_rows,
        (
            ("rule_id", "Mã quy chuẩn", "code"),
            ("label_vi", "Tên quy chuẩn", "text"),
            ("alert_count", "Cảnh báo", "int"),
            ("share_of_alerts_pct", "Tỷ lệ cảnh báo", "pct"),
            ("avg_score", "Điểm TB", "score"),
            ("flagged_volume_usd_estimate_fx_v1", "USD ước tính (fx_v1)", "usd"),
        ),
    ):
        blocks.append(tbl)

    shap_rows = _indexed_rows(facts, "shap_reasons_ranking")
    if tbl := _build_table(
        "Lý do mô hình (SHAP) nổi bật",
        shap_rows,
        (
            ("reason_code", "Mã lý do", "code"),
            ("label_vi", "Tên lý do", "text"),
            ("alert_count", "Cảnh báo", "int"),
            ("share_of_alerts_pct", "Tỷ lệ cảnh báo", "pct"),
            ("avg_positive_shap", "SHAP dương TB", "score"),
        ),
    ):
        blocks.append(tbl)
    return blocks


def _breakdown_blocks(facts: Mapping[str, str]) -> list[ChatBlock]:
    blocks: list[ChatBlock] = []
    kpis: list[ChatKpiItem] = []
    if (total := _to_int(facts.get("total_flagged_transactions"))) is not None:
        kpis.append(ChatKpiItem(label="Tổng GD gắn cờ", value=total, format="int"))
    if (cross := _to_int(facts.get("cross_currency_transactions"))) is not None:
        share = facts.get("cross_currency_share_pct")
        kpis.append(
            ChatKpiItem(
                label="GD chéo tiền tệ",
                value=cross,
                format="int",
                note=f"Tỷ trọng {share}" if share else None,
            )
        )
    if (share_f := _to_float(facts.get("cross_currency_share_pct"))) is not None:
        kpis.append(
            ChatKpiItem(label="Tỷ lệ chéo tiền tệ", value=share_f, format="pct")
        )
    if kpis:
        blocks.append(ChatKpiBlock(title="Tổng quan kênh và tiền tệ", items=kpis))

    fmt_rows = _indexed_rows(facts, "by_payment_format")
    if tbl := _build_table(
        "Phân bổ theo kênh thanh toán",
        fmt_rows,
        (
            ("payment_format", "Kênh thanh toán", "text"),
            ("alerts_touching_count", "Cảnh báo liên quan", "int"),
            ("flagged_transaction_count", "GD bị gắn cờ", "int"),
            ("share_of_flagged_txns_pct", "Tỷ trọng", "pct"),
            ("flagged_volume_usd_estimate_fx_v1", "USD ước tính (fx_v1)", "usd"),
        ),
    ):
        blocks.append(tbl)

    cur_rows = _indexed_rows(facts, "by_currency")
    if tbl := _build_table(
        "Phân bổ theo nguyên tệ",
        cur_rows,
        (
            ("currency", "Nguyên tệ", "text"),
            ("flagged_transaction_count", "GD bị gắn cờ", "int"),
            ("total_amount_paid_exact", "Tổng theo nguyên tệ", "decimal"),
            ("amount_usd_estimate_fx_v1", "USD ước tính (fx_v1)", "usd"),
            ("share_of_volume_pct", "Tỷ trọng giá trị", "pct"),
        ),
    ):
        blocks.append(tbl)
    return blocks


def _drift_network_blocks(
    facts: Mapping[str, str], *, prefer_network: bool
) -> list[ChatBlock]:
    blocks: list[ChatBlock] = []
    kpis: list[ChatKpiItem] = []
    psi_thresh = _to_float(facts.get("psi_threshold"))
    if psi_thresh is not None:
        kpis.append(ChatKpiItem(label="Ngưỡng PSI", value=psi_thresh, format="score"))
    if flagged := facts.get("any_drift_flagged"):
        is_flagged = flagged == "Có"
        kpis.append(
            ChatKpiItem(
                label="Độ trôi mô hình",
                value="Có độ trôi" if is_flagged else "Ổn định",
                format="text",
                tone="amber" if is_flagged else "neutral",
            )
        )
    for field, label in (
        ("open_network_summary.open_alerts_total", "Cảnh báo đang mở"),
        ("open_network_summary.cluster_count", "Tổng số cụm"),
        ("open_network_summary.multi_account_clusters", "Cụm đa tài khoản"),
    ):
        if (val := _to_int(facts.get(field))) is not None:
            kpis.append(ChatKpiItem(label=label, value=val, format="int"))
    if kpis:
        blocks.append(ChatKpiBlock(title="Giám sát độ trôi và mạng lưới", items=kpis))

    drift_rows = _indexed_rows(facts, "drift_days")
    psi_points = [
        ChatSeriesPoint(
            label=row["date"],
            value=psi,
            flagged=row.get("flagged") == "Có",
        )
        for row in drift_rows
        if row.get("date") and (psi := _to_float(row.get("score_psi"))) is not None
    ]
    if len(psi_points) >= 2:
        blocks.append(
            ChatSeriesBlock(
                title="Chỉ số PSI theo ngày",
                metric_label="PSI điểm",
                metric_format="score",
                threshold=psi_thresh,
                points=psi_points,
            )
        )

    drift_tbl = _build_table(
        "Độ trôi mô hình theo ngày",
        drift_rows,
        (
            ("date", "Ngày", "date"),
            ("txn_count", "Giao dịch", "int"),
            ("alert_count", "Cảnh báo", "int"),
            ("alert_rate_pct", "Tỷ lệ cảnh báo", "pct"),
            ("score_psi", "PSI", "score"),
            ("flagged", "Có drift", "bool"),
        ),
    )
    cluster_rows = _indexed_rows(facts, "open_network_summary.top_clusters")
    cluster_tbl = _build_table(
        "Cụm mạng lưới cảnh báo đang mở",
        cluster_rows,
        (
            ("cluster_id", "Mã cụm đã che", "code"),
            ("top_reason_names_vi", "Lý do nổi bật", "text"),
            ("alert_count", "Cảnh báo", "int"),
            ("node_count", "Số nút", "int"),
            ("edge_count", "Số cạnh", "int"),
            ("max_score", "Điểm cao nhất", "score"),
            ("total_amount_usd_estimate_fx_v1", "USD ước tính (fx_v1)", "usd"),
        ),
    )
    ordered = (cluster_tbl, drift_tbl) if prefer_network else (drift_tbl, cluster_tbl)
    for tbl in ordered:
        if tbl is not None:
            blocks.append(tbl)
    return blocks


def _rule_list_blocks(facts: Mapping[str, str]) -> list[ChatBlock]:
    rows = _indexed_rows(facts, "rules")
    tbl = _build_table(
        "Danh mục quy chuẩn AML",
        rows,
        (
            ("rule_id", "Mã quy chuẩn", "code"),
            ("name_vi", "Tên quy chuẩn", "text"),
            ("category", "Nhóm", "code"),
            ("role", "Vai trò", "code"),
            ("threshold_summary", "Ngưỡng / Điều kiện", "text"),
            ("auto_locks_account", "Tự khoá TK", "bool"),
        ),
    )
    return [tbl] if tbl else []


def _extract_external_refs(
    facts: Mapping[str, str], field: str
) -> list[ExternalReference]:
    out: list[ExternalReference] = []
    for row in _indexed_rows(facts, field):
        url = row.get("url", "")
        title = row.get("title", "")
        raw_kind = row.get("kind", "standard")
        if not title or not _trusted_reference(url):
            continue
        kind = cast(
            ReferenceKind,
            raw_kind if raw_kind in _VALID_REF_KINDS else "standard",
        )
        out.append(ExternalReference(title=title, url=url, kind=kind))
    return out


def _rule_detail_block(facts: Mapping[str, str]) -> ChatRuleBlock | None:
    rule_id = facts.get("rule_id")
    if not rule_id:
        return None
    raw_cat = facts.get("category", "policy")
    category = cast(Category, raw_cat if raw_cat in _VALID_CATEGORIES else "policy")
    raw_role = facts.get("role", "feature_and_evidence")
    role = cast(Role, raw_role if raw_role in _VALID_ROLES else "feature_and_evidence")

    scalars: dict[str, str] = {}
    lists: dict[str, dict[int, str]] = {}
    features: dict[int, dict[str, str]] = {}
    for path, val in facts.items():
        if not path.startswith("parameters."):
            continue
        sub = path.removeprefix("parameters.")
        if sub.startswith("features["):
            idx_str, sep, field = sub[len("features[") :].partition("].")
            if sep and idx_str.isdigit():
                features.setdefault(int(idx_str), {})[field] = val
            continue
        if "[" in sub and sub.endswith("]"):
            base, _, idx_str = sub[:-1].partition("[")
            if idx_str.isdigit():
                lists.setdefault(base, {})[int(idx_str)] = val
                continue
        scalars[sub] = val

    params: list[ChatKeyValue] = [
        ChatKeyValue(key=k, value=v) for k, v in scalars.items()
    ]
    for k, indexed in lists.items():
        params.append(
            ChatKeyValue(
                key=k,
                value=", ".join(indexed[i] for i in sorted(indexed)),
            )
        )
    if features:
        feat_summary = ", ".join(
            f"{features[i].get('feature', '')} ({features[i].get('label', '')})".strip()
            for i in sorted(features)
        )
        params.append(ChatKeyValue(key="features", value=feat_summary))

    return ChatRuleBlock(
        rule_id=rule_id,
        name_vi=facts.get("name_vi", rule_id),
        category=category,
        role=role,
        exact_logic=facts.get("exact_logic", ""),
        parameters=params,
        reviewer_guidance=facts.get("reviewer_guidance", ""),
        source_code_ref=facts.get("source_code_ref", ""),
        references=_extract_external_refs(facts, "references"),
        auto_locks_account=False,
    )


def _legal_entry(
    row: Mapping[str, str],
    official_urls: Mapping[str, str],
) -> ChatLegalEntry | None:
    ref = row.get("ref")
    text = row.get("text")
    if not ref or not text:
        return None
    doc_id = row.get("doc_id", "")
    candidate_url = row.get("url") or official_urls.get(doc_id, "")
    return ChatLegalEntry(
        ref=ref,
        doc_number=row.get("doc_number", doc_id),
        document_title=row.get("document_title"),
        heading=row.get("heading", ref),
        effective_from=row.get("effective_from", ""),
        text=text,
        url=candidate_url if _official_source(candidate_url) else None,
        parts=[
            p
            for p in (row.get("parts", "").split(" · ") if row.get("parts") else [])
            if p
        ],
        matched_by=row.get("matched_by"),
    )


def _legal_doc_table(facts: Mapping[str, str]) -> ChatTableBlock | None:
    rows = _indexed_rows(facts, "documents")
    return _build_table(
        "Danh mục văn bản pháp lý",
        rows,
        (
            ("doc_number", "Số hiệu", "code"),
            ("title", "Văn bản", "text"),
            ("issuer", "Cơ quan ban hành", "text"),
            ("issued", "Ngày ban hành", "date"),
            ("effective_from", "Hiệu lực từ", "date"),
            ("status_note", "Tình trạng", "text"),
        ),
    )


def _glossary_block(
    facts: Mapping[str, str],
) -> tuple[ChatGlossaryBlock | None, list[ChatFollowup]]:
    term_id = facts.get("term_id")
    if not term_id:
        return None, []
    related_rules = _string_list(facts, "related_rule_ids")
    ref_rows = _indexed_rows(facts, "legal_refs")
    legal_refs: list[ChatLegalRefItem] = []
    followups: list[ChatFollowup] = [
        ChatFollowup(label=f"Quy chuẩn {rid}", query=f"Giải thích quy chuẩn {rid}")
        for rid in related_rules[:3]
    ]
    for row in ref_rows:
        url = row.get("url", "")
        art_ref = row.get("article_ref")
        legal_refs.append(
            ChatLegalRefItem(
                doc_number=row.get("doc_number", ""),
                title=row.get("title", ""),
                article=row.get("article", ""),
                effective_from=row.get("effective_from", ""),
                url=url if _official_source(url) else None,
                article_ref=art_ref,
            )
        )
        if art_ref:
            followups.append(ChatFollowup(label=f"Đọc {art_ref}", query=art_ref))
    return (
        ChatGlossaryBlock(
            term_id=term_id,
            term_vi=facts.get("term_vi", term_id),
            term_en=facts.get("term_en", ""),
            definition_vi=facts.get("definition_vi", ""),
            relevance_in_system=facts.get("relevance_in_system", ""),
            related_rule_ids=related_rules,
            standard_reference=facts.get("standard_reference", ""),
            legal_refs=legal_refs,
            external_refs=_extract_external_refs(facts, "external_refs"),
        ),
        followups,
    )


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
    if name == "get_legal_article":
        heading = facts.get("heading") or facts.get("document_title") or _LABELS[name]
        return (
            _first_sentence(heading),
            "Nguyên văn điều khoản và ngày hiệu lực được trích dẫn bên dưới.",
        )
    if name == "search_legal_articles":
        title = facts.get("results[0].heading", _LABELS[name])
        return (
            f"Điều khoản khớp đầu tiên là {title.rstrip('.')}.",
            "Nguyên văn và số hiệu các điều khoản khớp được trích dẫn bên dưới.",
        )
    if name == "list_legal_documents":
        title = facts.get("documents[0].title", _LABELS[name])
        count = metric("count", "Danh mục có số văn bản là")
        return (
            f"{count}, gồm {title.rstrip('.')}." if count else _first_sentence(title),
            "Bảng bên dưới ghi ngày ban hành và ngày hiệu lực.",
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
    return (
        _first_sentence(facts.get("definition_vi", _LABELS[name])),
        _first_sentence(
            facts.get("relevance_in_system", "Xem nguồn trích dẫn để đọc thêm")
        ),
    )


def _official_source(url: str) -> bool:
    try:
        target = urlsplit(url)
    except ValueError:
        return False
    return target.scheme == "https" and target.netloc in {
        "datafiles.chinhphu.vn",
        "congbaocdn.chinhphu.vn",
    }


def _trusted_reference(url: str) -> bool:
    try:
        target = urlsplit(url)
    except ValueError:
        return False
    return target.scheme == "https" and target.netloc in {
        "datafiles.chinhphu.vn",
        "congbaocdn.chinhphu.vn",
        "en.wikipedia.org",
        "vi.wikipedia.org",
        "www.fatf-gafi.org",
    }


def _legal_citations(
    name: str, facts: dict[str, str], official_urls: Mapping[str, str]
) -> list[ChatCitation]:
    prefixes = {
        "lookup_banking_term": "legal_refs",
        "list_legal_documents": "documents",
        "search_legal_articles": "results",
    }
    if name == "get_legal_article":
        rows = [""]
    elif name in prefixes:
        prefix = prefixes[name]
        rows = list(
            dict.fromkeys(
                path.partition(".")[0] + "."
                for path in facts
                if path.startswith(prefix + "[")
            )
        )
    else:
        return []
    citations = []
    for row in rows:
        url = facts.get(row + "url") or official_urls.get(
            facts.get(row + "doc_id", ""), ""
        )
        if not _official_source(url):
            continue
        source_id = next(
            (
                facts[row + field]
                for field in ("ref", "article_ref", "doc_number")
                if row + field in facts
            ),
            name,
        )
        label = " · ".join(
            facts[row + field]
            for field in (
                "doc_number",
                "title",
                "document_title",
                "heading",
                "article",
                "effective_from",
            )
            if row + field in facts
        )
        citations.append(
            ChatCitation(
                source_type="legal_document",
                source_id=source_id,
                label=label,
                reference=url,
            )
        )
    return citations


def present(
    lines: list[str],
    calls: Sequence[ChatToolCall],
    sources: list[str],
    *,
    official_urls: Mapping[str, str] | None = None,
    verbatim: Mapping[str, str] | None = None,
    prefer_network: bool = False,
) -> tuple[str, list[ChatBlock], list[ChatCitation], list[ChatFollowup]]:
    blocks: list[ChatBlock] = []
    legal_entries: list[ChatLegalEntry] = []
    fetched_refs: set[str] = set()
    summaries: list[tuple[str, str]] = []
    citations: list[ChatCitation] = []
    followups: list[ChatFollowup] = []
    urls = official_urls or {}

    for index, call in enumerate(calls):
        prefix = f"- `{call.name}[{index}]."
        group = [line for line in lines if line.startswith(prefix)]
        if not group:
            continue
        facts = dict(line[len(prefix) :].split("`: ", 1) for line in group)
        facts = {
            path: unescape_markdown(unescape(value)) for path, value in facts.items()
        }
        excerpts = {
            path: verbatim[f"{call.name}[{index}].{path}"]
            for path in facts
            if verbatim and f"{call.name}[{index}].{path}" in verbatim
        }

        if call.name == "get_aml_summary":
            blocks.extend(_summary_blocks(facts))
        elif call.name == "get_aml_trends":
            blocks.extend(_trends_blocks(facts))
        elif call.name == "get_top_flagged_rules":
            blocks.extend(_top_rules_blocks(facts))
        elif call.name == "get_channel_and_currency_breakdown":
            blocks.extend(_breakdown_blocks(facts))
        elif call.name == "get_aml_drift_and_network_overview":
            blocks.extend(_drift_network_blocks(facts, prefer_network=prefer_network))
        elif call.name == "list_aml_rules":
            blocks.extend(_rule_list_blocks(facts))
        elif call.name == "get_aml_rule_detail":
            if rule_block := _rule_detail_block(facts):
                blocks.append(rule_block)
        elif call.name == "lookup_banking_term":
            glossary_block, term_followups = _glossary_block(facts)
            if glossary_block:
                blocks.append(glossary_block)
            followups.extend(term_followups)
        elif call.name == "get_legal_article":
            merged = {**facts, **excerpts}
            parts = _string_list(facts, "parts")
            merged["parts"] = " · ".join(parts)
            if entry := _legal_entry(merged, urls):
                legal_entries.append(entry)
                fetched_refs.add(entry.ref)
                for p in entry.parts[:4]:
                    short = p.rsplit("/", 1)[-1]
                    followups.append(ChatFollowup(label=f"Xem {short}", query=p))
        elif call.name == "search_legal_articles":
            for row in _indexed_rows(facts, "results", excerpts):
                if entry := _legal_entry(row, urls):
                    legal_entries.append(entry)
                    fetched_refs.add(entry.ref)
        elif call.name == "list_legal_documents":
            if tbl := _legal_doc_table(facts):
                blocks.append(tbl)

        legal_sources = _legal_citations(call.name, facts, urls)
        if legal_sources and call.name != "lookup_banking_term":
            citations.extend(legal_sources)
            summaries.append(_summarize(call.name, facts))
            continue

        summaries.append(_summarize(call.name, facts))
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
        if call.name in {"get_aml_rule_detail", "lookup_banking_term"}:
            ext_field = (
                "references" if call.name == "get_aml_rule_detail" else "external_refs"
            )
            for ref in _extract_external_refs(facts, ext_field):
                citations.append(
                    ChatCitation(
                        source_type="external_reference",
                        source_id=source_id,
                        label=ref.title,
                        reference=ref.url,
                    )
                )
        citations.extend(legal_sources)

    if legal_entries:
        blocks.append(
            ChatLegalBlock(
                title="Nguyên văn điều khoản pháp lý",
                entries=legal_entries[:20],
            )
        )

    dedup_citations: list[ChatCitation] = []
    seen_cites: set[tuple[str, str]] = set()
    for c in citations:
        cite_key = (c.source_type, c.reference)
        if cite_key in seen_cites:
            continue
        seen_cites.add(cite_key)
        dedup_citations.append(c)

    dedup_followups: list[ChatFollowup] = []
    seen_queries: set[str] = set()
    for fu in followups:
        if fu.query in fetched_refs or fu.query in seen_queries:
            continue
        seen_queries.add(fu.query)
        dedup_followups.append(fu)
        if len(dedup_followups) >= 6:
            break

    if not summaries:
        return "", blocks, dedup_citations, dedup_followups
    headline, detail = summaries[0]
    if len(summaries) > 1:
        # Summaries for multi-tool questions keep one sentence per result.
        headline = " ".join(first for first, _ in summaries[:4])
        detail = ""
    return f"{headline} {detail}".strip(), blocks, dedup_citations, dedup_followups
