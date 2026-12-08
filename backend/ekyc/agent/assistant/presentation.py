"""Build typed UI blocks, citations, followups, data scope, and argument summaries
directly from validated tool responses."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast
from urllib.parse import urlsplit

from ekyc.agent.assistant.catalog import LEGAL_REF, AssistantCatalog
from ekyc.agent.guardrails.pii import contains_pii
from ekyc.contracts.chatbot import (
    CalendarMode,
    Category,
    ExternalReference,
    ReferenceKind,
    Role,
    ToolResponse,
)
from ekyc.contracts.chatbot_api import (
    ChatBlock,
    ChatCitation,
    ChatDataScope,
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
    "get_legal_outline": "Mục lục văn bản pháp lý",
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
_VALID_REF_KINDS: frozenset[str] = frozenset({"wikipedia", "standard"})
_TREND_DIRECTION_VI = {
    "increasing": "Tăng",
    "decreasing": "Giảm",
    "stable": "Ổn định",
    "insufficient_points": "Chưa đủ điểm",
}


@dataclass(frozen=True)
class ExecutedCall:
    name: str
    arguments: dict[str, Any]
    response: ToolResponse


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


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    return None


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    return None


def _vi_number(value: Any) -> str | None:
    """A ratio, score or percentage for a card's sub-line: at most four decimals, `,` for
    the decimal point (0.05291630327701569 -> "0,0529")."""
    number = _as_float(value)
    if number is None:
        return None
    return f"{number:.4f}".rstrip("0").rstrip(".").replace(".", ",")


def _build_table(
    title: str,
    rows: Sequence[Mapping[str, Any]],
    spec: Sequence[tuple[str, str, ColumnFormat]],
    *,
    subtitle: str | None = None,
) -> ChatTableBlock | None:
    if not rows:
        return None
    cleaned_rows: list[dict[str, str | int | float | bool | None]] = []
    present: set[str] = set()
    for raw in rows[:50]:
        out: dict[str, str | int | float | bool | None] = {}
        for key, _label, _fmt in spec:
            if key not in raw or raw[key] is None:
                continue
            val = raw[key]
            if isinstance(val, list):
                joined = " · ".join(
                    str(item) for item in val if isinstance(item, str) and item
                )
                if joined and not contains_pii(joined):
                    out[key] = joined
                    present.add(key)
            elif isinstance(val, str):
                if contains_pii(val):
                    continue
                out[key] = val
                present.add(key)
            elif isinstance(val, bool | int | float):
                out[key] = val
                present.add(key)
        if out:
            cleaned_rows.append(out)
    active_spec = [(k, lbl, fmt) for k, lbl, fmt in spec if k in present]
    if not active_spec or not cleaned_rows:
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
    typed_rows: list[dict[str, str | int | float | bool | None]] = [
        {key: row.get(key) for key, _, _ in active_spec} for row in cleaned_rows
    ]
    return ChatTableBlock(
        title=title, subtitle=subtitle, columns=columns, rows=typed_rows
    )


def _summary_blocks(data: Mapping[str, Any]) -> list[ChatBlock]:
    blocks: list[ChatBlock] = []
    items: list[ChatKpiItem] = []

    def add_int(
        val: Any,
        label: str,
        note: str | None = None,
        tone: Literal["neutral", "green", "amber", "red"] = "neutral",
    ) -> None:
        n = _as_int(val)
        if n is not None:
            items.append(
                ChatKpiItem(label=label, value=n, format="int", note=note, tone=tone)
            )

    add_int(data.get("total_transactions_monitored"), "Giao dịch giám sát")
    alert_rate = _vi_number(data.get("alert_rate_pct"))
    add_int(
        data.get("total_alerts"),
        "Số cảnh báo",
        note=f"Tỷ lệ {alert_rate}%" if alert_rate is not None else None,
    )
    txn_rate = _vi_number(data.get("flagged_txn_rate_pct"))
    add_int(
        data.get("flagged_transaction_count"),
        "GD bị gắn cờ",
        note=f"Tỷ lệ {txn_rate}%" if txn_rate is not None else None,
    )
    add_int(data.get("unique_flagged_accounts"), "Tài khoản gắn cờ")
    if isinstance(usd := data.get("flagged_volume_usd_estimate_fx_v1"), str) and usd:
        items.append(ChatKpiItem(label="Giá trị ước tính", value=usd, format="usd"))
    risk = data.get("risk_score_stats")
    if (
        isinstance(risk, Mapping)
        and (avg := _as_float(risk.get("avg_score"))) is not None
    ):
        notes: list[str] = []
        if (top := _vi_number(risk.get("max_score"))) is not None:
            notes.append(f"Cao nhất {top}")
        if (threshold := _vi_number(risk.get("active_threshold"))) is not None:
            notes.append(f"Ngưỡng ≥ {threshold}")
        items.append(
            ChatKpiItem(
                label="Điểm rủi ro TB",
                value=avg,
                format="score",
                note=" · ".join(notes) if notes else None,
            )
        )
    if (err_n := _as_int(data.get("check_error_alerts"))) is not None:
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
    rev = data.get("review_status_breakdown") or {}
    out = data.get("reviewer_outcome_breakdown") or {}
    hitl_specs: tuple[
        tuple[Any, str, Literal["neutral", "green", "amber", "red"]], ...
    ] = (
        (rev.get("open"), "Đang mở", "neutral"),
        (rev.get("in_review"), "Đang thẩm định", "neutral"),
        (rev.get("decided"), "Đã quyết định", "neutral"),
        (out.get("GREEN_dismiss"), "Bỏ qua (Xanh)", "green"),
        (out.get("AMBER_watch"), "Theo dõi (Vàng)", "amber"),
        (out.get("RED_lock"), "Khoá tài khoản (Đỏ)", "red"),
    )
    for raw_val, label, tone in hitl_specs:
        if (val := _as_int(raw_val)) is not None:
            hitl.append(ChatKpiItem(label=label, value=val, format="int", tone=tone))
    if hitl:
        blocks.append(ChatKpiBlock(title="Tiến độ thẩm định", items=hitl))

    currency_rows = data.get("flagged_volume_by_currency") or []
    if tbl := _build_table(
        "Giá trị gắn cờ theo nguyên tệ",
        currency_rows,
        (
            ("currency", "Nguyên tệ", "text"),
            ("transaction_count", "GD gắn cờ", "int"),
            ("total_amount", "Tổng nguyên tệ", "decimal"),
            ("amount_usd_estimate_fx_v1", "USD ước tính", "usd"),
        ),
    ):
        blocks.append(tbl)
    return blocks


def _trends_blocks(data: Mapping[str, Any]) -> list[ChatBlock]:
    blocks: list[ChatBlock] = []
    pc = data.get("period_change_summary")
    period_items: list[ChatKpiItem] = []
    if isinstance(pc, Mapping):
        if (delta := _as_int(pc.get("count_delta"))) is not None:
            period_items.append(
                ChatKpiItem(
                    label="Chênh lệch cảnh báo",
                    value=delta,
                    format="int",
                    delta_pct=_as_float(pc.get("count_delta_pct")),
                )
            )
        if (vol_pct := _as_float(pc.get("volume_delta_pct"))) is not None:
            period_items.append(
                ChatKpiItem(label="Thay đổi giá trị USD", value=vol_pct, format="pct")
            )
        if isinstance(direction := pc.get("trend_direction"), str):
            period_items.append(
                ChatKpiItem(
                    label="Xu hướng chung",
                    value=_TREND_DIRECTION_VI.get(direction, direction),
                    format="text",
                )
            )
    if period_items:
        blocks.append(ChatKpiBlock(title="Biến động trong kỳ", items=period_items))

    rows = data.get("series") or []
    if len(rows) >= 2:
        points: list[ChatSeriesPoint] = []
        for row in rows:
            raw_val = (
                row.get("alert_count")
                if row.get("alert_count") is not None
                else row.get("alerts_touching_count")
            )
            val = _as_float(raw_val)
            label = row.get("date")
            if val is None or not isinstance(label, str) or not label:
                continue
            dim = row.get("dimension_value")
            raw_delta = (
                row.get("alert_count_delta_pct_vs_prev_day")
                if row.get("alert_count_delta_pct_vs_prev_day") is not None
                else row.get("alerts_touching_delta_pct_vs_prev_day")
            )
            points.append(
                ChatSeriesPoint(
                    label=label,
                    value=val,
                    group=dim if isinstance(dim, str) and dim != "ALL" else None,
                    delta_pct=_as_float(raw_delta),
                    flagged=bool(row.get("drift_flagged")),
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
            ("flagged_volume_usd_estimate_fx_v1", "USD ước tính", "usd"),
            ("score_psi", "PSI", "score"),
            ("alert_count_delta_pct_vs_prev_day", "Thay đổi vs ngày trước", "pct"),
            ("alerts_touching_delta_pct_vs_prev_day", "Thay đổi vs ngày trước", "pct"),
        ]
    )
    if tbl := _build_table("Chuỗi xu hướng cảnh báo AML", rows, spec):
        blocks.append(tbl)
    return blocks


def _top_rules_blocks(data: Mapping[str, Any]) -> list[ChatBlock]:
    blocks: list[ChatBlock] = []
    if tbl := _build_table(
        "Luật tốc độ nổi bật",
        data.get("velocity_rules_ranking") or [],
        (
            ("rule_id", "Mã quy chuẩn", "code"),
            ("label_vi", "Tên quy chuẩn", "text"),
            ("alert_count", "Cảnh báo", "int"),
            ("share_of_alerts_pct", "Tỷ lệ cảnh báo", "pct"),
            ("avg_score", "Điểm TB", "score"),
            ("flagged_volume_usd_estimate_fx_v1", "USD ước tính", "usd"),
        ),
    ):
        blocks.append(tbl)
    if tbl := _build_table(
        "Lý do mô hình (SHAP) nổi bật",
        data.get("shap_reasons_ranking") or [],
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


def _breakdown_blocks(data: Mapping[str, Any]) -> list[ChatBlock]:
    blocks: list[ChatBlock] = []
    kpis: list[ChatKpiItem] = []
    if (total := _as_int(data.get("total_flagged_transactions"))) is not None:
        kpis.append(ChatKpiItem(label="Tổng GD gắn cờ", value=total, format="int"))
    if (cross := _as_int(data.get("cross_currency_transactions"))) is not None:
        share = _vi_number(data.get("cross_currency_share_pct"))
        kpis.append(
            ChatKpiItem(
                label="GD chéo tiền tệ",
                value=cross,
                format="int",
                note=f"Tỷ trọng {share}%" if share is not None else None,
            )
        )
    if kpis:
        blocks.append(ChatKpiBlock(title="Tổng quan kênh và tiền tệ", items=kpis))

    if tbl := _build_table(
        "Phân bổ theo kênh thanh toán",
        data.get("by_payment_format") or [],
        (
            ("payment_format", "Kênh thanh toán", "text"),
            ("alerts_touching_count", "Cảnh báo liên quan", "int"),
            ("flagged_transaction_count", "GD bị gắn cờ", "int"),
            ("share_of_flagged_txns_pct", "Tỷ trọng", "pct"),
            ("flagged_volume_usd_estimate_fx_v1", "USD ước tính", "usd"),
        ),
    ):
        blocks.append(tbl)

    if tbl := _build_table(
        "Phân bổ theo nguyên tệ",
        data.get("by_currency") or [],
        (
            ("currency", "Nguyên tệ", "text"),
            ("flagged_transaction_count", "GD bị gắn cờ", "int"),
            ("total_amount_paid_exact", "Tổng theo nguyên tệ", "decimal"),
            ("amount_usd_estimate_fx_v1", "USD ước tính", "usd"),
            ("share_of_volume_pct", "Tỷ trọng giá trị", "pct"),
        ),
    ):
        blocks.append(tbl)
    return blocks


def _drift_network_blocks(data: Mapping[str, Any]) -> list[ChatBlock]:
    blocks: list[ChatBlock] = []
    kpis: list[ChatKpiItem] = []
    psi_thresh = _as_float(data.get("psi_threshold"))
    if psi_thresh is not None:
        kpis.append(ChatKpiItem(label="Ngưỡng PSI", value=psi_thresh, format="score"))
    if isinstance(flagged := data.get("any_drift_flagged"), bool):
        kpis.append(
            ChatKpiItem(
                label="Độ trôi mô hình",
                value="Có độ trôi" if flagged else "Ổn định",
                format="text",
                tone="amber" if flagged else "neutral",
            )
        )
    net = data.get("open_network_summary") or {}
    for field, label in (
        ("open_alerts_total", "Cảnh báo đang mở"),
        ("cluster_count", "Tổng số cụm"),
        ("multi_account_clusters", "Cụm đa tài khoản"),
    ):
        if (val := _as_int(net.get(field))) is not None:
            kpis.append(ChatKpiItem(label=label, value=val, format="int"))
    if kpis:
        blocks.append(ChatKpiBlock(title="Giám sát độ trôi và mạng lưới", items=kpis))

    drift_rows = data.get("drift_days") or []
    psi_points = [
        ChatSeriesPoint(
            label=row["date"],
            value=psi,
            flagged=bool(row.get("flagged")),
        )
        for row in drift_rows
        if isinstance(row.get("date"), str)
        and (psi := _as_float(row.get("score_psi"))) is not None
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

    if drift_tbl := _build_table(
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
    ):
        blocks.append(drift_tbl)

    if cluster_tbl := _build_table(
        "Cụm mạng lưới cảnh báo đang mở",
        net.get("top_clusters") or [],
        (
            ("cluster_id", "Mã cụm đã che", "code"),
            ("top_reason_names_vi", "Lý do nổi bật", "text"),
            ("alert_count", "Cảnh báo", "int"),
            ("node_count", "Số nút", "int"),
            ("edge_count", "Số cạnh", "int"),
            ("max_score", "Điểm cao nhất", "score"),
            ("total_amount_usd_estimate_fx_v1", "USD ước tính", "usd"),
        ),
    ):
        blocks.append(cluster_tbl)
    return blocks


def _rule_list_blocks(data: Mapping[str, Any]) -> list[ChatBlock]:
    tbl = _build_table(
        "Danh mục quy chuẩn AML",
        data.get("rules") or [],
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


def _extract_external_refs(items: Any) -> list[ExternalReference]:
    if not isinstance(items, list):
        return []
    out: list[ExternalReference] = []
    for row in items:
        if not isinstance(row, Mapping):
            continue
        url = str(row.get("url") or "")
        title = str(row.get("title") or "")
        raw_kind = str(row.get("kind") or "standard")
        if not title or not _trusted_reference(url):
            continue
        kind = cast(
            ReferenceKind,
            raw_kind if raw_kind in _VALID_REF_KINDS else "standard",
        )
        out.append(ExternalReference(title=title, url=url, kind=kind))
    return out


def _rule_detail_block(data: Mapping[str, Any]) -> ChatRuleBlock | None:
    rule_id = data.get("rule_id")
    if not isinstance(rule_id, str) or not rule_id:
        return None
    if data.get("auto_locks_account") is not False:
        return None
    raw_cat = str(data.get("category") or "policy")
    category = cast(Category, raw_cat if raw_cat in _VALID_CATEGORIES else "policy")
    raw_role = str(data.get("role") or "feature_and_evidence")
    role = cast(Role, raw_role if raw_role in _VALID_ROLES else "feature_and_evidence")

    params: list[ChatKeyValue] = []
    raw_params = data.get("parameters")
    if isinstance(raw_params, Mapping):
        for k, v in raw_params.items():
            if k == "features" and isinstance(v, list):
                summary = ", ".join(
                    f"{f.get('feature', '')} ({f.get('label', '')})".strip()
                    for f in v
                    if isinstance(f, Mapping)
                )
                if summary and not contains_pii(summary):
                    params.append(ChatKeyValue(key="features", value=summary))
            elif isinstance(v, list):
                joined = ", ".join(str(item) for item in v)
                if joined and not contains_pii(joined):
                    params.append(ChatKeyValue(key=str(k), value=joined))
            elif isinstance(v, bool):
                params.append(ChatKeyValue(key=str(k), value="Có" if v else "Không"))
            elif isinstance(v, int | float | str):
                text = str(v)
                if text and not contains_pii(text):
                    params.append(ChatKeyValue(key=str(k), value=text))

    return ChatRuleBlock(
        rule_id=rule_id,
        name_vi=str(data.get("name_vi") or rule_id),
        category=category,
        role=role,
        exact_logic=str(data.get("exact_logic") or ""),
        parameters=params,
        reviewer_guidance=str(data.get("reviewer_guidance") or ""),
        source_code_ref=str(data.get("source_code_ref") or ""),
        references=_extract_external_refs(data.get("references")),
        legal_refs=_legal_ref_items(data),
        auto_locks_account=False,
    )


def _legal_entry(row: Mapping[str, Any]) -> ChatLegalEntry | None:
    ref = row.get("ref")
    text = row.get("text")
    if not isinstance(ref, str) or not ref or not isinstance(text, str) or not text:
        return None
    doc_id = str(row.get("doc_id") or "")
    candidate_url = str(row.get("source_url") or "")
    parts = [part["ref"] for part in _legal_rows(row, "children")]
    return ChatLegalEntry(
        ref=ref,
        doc_number=str(row.get("doc_number") or doc_id),
        document_title=str(row["document_title"])
        if isinstance(row.get("document_title"), str)
        else None,
        heading=str(row.get("heading") or ref),
        effective_from=str(row.get("effective_from") or ""),
        text=text,
        url=candidate_url if _official_source(candidate_url) else None,
        parts=parts,
        matched_by=str(row["matched_by"])
        if isinstance(row.get("matched_by"), str)
        else None,
    )


def _legal_doc_table(data: Mapping[str, Any]) -> ChatTableBlock | None:
    return _build_table(
        "Danh mục văn bản pháp lý",
        data.get("documents") or [],
        (
            ("doc_number", "Số hiệu", "code"),
            ("title", "Văn bản", "text"),
            ("issuer", "Cơ quan ban hành", "text"),
            ("issued", "Ngày ban hành", "date"),
            ("effective_from", "Hiệu lực từ", "date"),
            ("status_note", "Tình trạng", "text"),
        ),
    )


def _legal_ref_items(data: Mapping[str, Any]) -> list[ChatLegalRefItem]:
    """The provisions a rule or term cites, from its `legal_refs`."""
    items: list[ChatLegalRefItem] = []
    for row in _legal_rows(data, "legal_refs"):
        url = str(row.get("source_url") or "")
        items.append(
            ChatLegalRefItem(
                doc_number=str(row.get("doc_number") or ""),
                title=str(row.get("title") or ""),
                article=str(row.get("path") or ""),
                effective_from=str(row.get("effective_from") or ""),
                url=url if _official_source(url) else None,
                article_ref=row["ref"] if isinstance(row.get("ref"), str) else None,
            )
        )
    return items


def _glossary_block(
    data: Mapping[str, Any],
) -> tuple[ChatGlossaryBlock | None, list[ChatFollowup]]:
    term_id = data.get("term_id")
    if not isinstance(term_id, str) or not term_id:
        return None, []
    related_rules = [
        r for r in (data.get("related_rule_ids") or []) if isinstance(r, str)
    ]
    followups: list[ChatFollowup] = [
        ChatFollowup(label=f"Quy chuẩn {rid}", query=f"Giải thích quy chuẩn {rid}")
        for rid in related_rules[:3]
    ]
    legal_refs = _legal_ref_items(data)
    followups.extend(
        ChatFollowup(label=f"Đọc {ref.article_ref}", query=ref.article_ref)
        for ref in legal_refs
        if ref.article_ref
    )
    return (
        ChatGlossaryBlock(
            term_id=term_id,
            term_vi=str(data.get("term_vi") or term_id),
            term_en=str(data.get("term_en") or ""),
            definition_vi=str(data.get("definition_vi") or ""),
            relevance_in_system=str(data.get("relevance_in_system") or ""),
            related_rule_ids=related_rules,
            standard_reference=str(data.get("standard_reference") or ""),
            legal_refs=legal_refs,
            external_refs=_extract_external_refs(data.get("external_refs")),
        ),
        followups,
    )


def _legal_rows(data: Mapping[str, Any], field: str) -> list[Mapping[str, Any]]:
    return [row for row in (data.get(field) or []) if isinstance(row, Mapping)]


def _legal_citations(
    name: str, data: Mapping[str, Any], mentioned: set[str]
) -> list[ChatCitation]:
    if name == "get_legal_article":
        children = _legal_rows(data, "children")
        rows = [
            data,
            *children,
            *(p for child in children for p in _legal_rows(child, "children")),
        ]
    elif name in {"lookup_banking_term", "get_aml_rule_detail"}:
        rows = _legal_rows(data, "legal_refs")
    elif name == "list_legal_documents":
        rows = [
            {
                **doc,
                "ref": doc["doc_id"],
                "path": doc["title"],
                "source_url": f"{doc['url']}#page=1",
            }
            for doc in _legal_rows(data, "documents")
        ]
    elif name == "get_legal_outline":
        rows = _legal_rows(data, "nodes")
    elif name == "search_legal_articles":
        rows = _legal_rows(data, "results")
    else:
        return []

    out: list[ChatCitation] = []
    for row in rows:
        ref = str(row.get("ref") or "")
        doc_id = str(row.get("doc_id") or "")
        source_url = str(row.get("source_url") or "")
        if not _official_source(source_url) or not re.fullmatch(
            r"[A-Z][A-Z0-9_]+", doc_id
        ):
            continue
        if ref != doc_id and (
            not ref.startswith(f"{doc_id}/") or not LEGAL_REF.fullmatch(ref)
        ):
            continue
        if (
            name == "get_legal_outline"
            and ref != doc_id
            and ref.casefold() not in mentioned
        ):
            continue
        out.append(
            ChatCitation(
                source_type="legal_document",
                source_id=ref,
                label=str(row.get("path") or ref),
                reference=f"/laws/{doc_id}#{ref}",
                source_url=source_url,
            )
        )
    return out


def build_presentation(
    executed: Sequence[ExecutedCall],
    *,
    answer: str = "",
) -> tuple[list[ChatBlock], list[ChatCitation], list[ChatFollowup]]:
    """Build typed UI blocks, deduplicated citations, and followups from executed tools."""
    blocks: list[ChatBlock] = []
    legal_entries: list[ChatLegalEntry] = []
    fetched_refs: set[str] = set()
    citations: list[ChatCitation] = []
    followups: list[ChatFollowup] = []
    mentioned = {match[0].casefold() for match in LEGAL_REF.finditer(answer)}

    for index, call in enumerate(executed):
        res = call.response
        if res.status != "ok":
            if res.status == "not_found" and call.name in {
                "get_legal_article",
                "search_legal_articles",
            }:
                for ref in (res.data.get("suggested_refs") or [])[:3]:
                    if isinstance(ref, str) and LEGAL_REF.fullmatch(ref):
                        followups.append(ChatFollowup(label=f"Tra {ref}", query=ref))
            continue

        data = res.data
        if call.name == "get_aml_summary":
            blocks.extend(_summary_blocks(data))
        elif call.name == "get_aml_trends":
            blocks.extend(_trends_blocks(data))
        elif call.name == "get_top_flagged_rules":
            blocks.extend(_top_rules_blocks(data))
        elif call.name == "get_channel_and_currency_breakdown":
            blocks.extend(_breakdown_blocks(data))
        elif call.name == "get_aml_drift_and_network_overview":
            blocks.extend(_drift_network_blocks(data))
        elif call.name == "list_aml_rules":
            blocks.extend(_rule_list_blocks(data))
        elif call.name == "get_aml_rule_detail":
            if rule_block := _rule_detail_block(data):
                blocks.append(rule_block)
        elif call.name == "lookup_banking_term":
            glossary_block, term_followups = _glossary_block(data)
            if glossary_block:
                blocks.append(glossary_block)
            followups.extend(term_followups)
        elif call.name == "get_legal_article":
            if entry := _legal_entry(data):
                legal_entries.append(entry)
                fetched_refs.add(entry.ref)
                for p in entry.parts[:4]:
                    short = p.rsplit("/", 1)[-1]
                    followups.append(ChatFollowup(label=f"Xem {short}", query=p))
        elif call.name == "search_legal_articles":
            if table := _build_table(
                "Điều khoản phù hợp",
                _legal_rows(data, "results"),
                (
                    ("ref", "Mã điều khoản", "code"),
                    ("doc_number", "Số hiệu văn bản", "code"),
                    ("path", "Vị trí", "text"),
                    ("heading", "Tiêu đề", "text"),
                ),
            ):
                blocks.append(table)
        elif call.name == "list_legal_documents":
            if tbl := _legal_doc_table(data):
                blocks.append(tbl)

        legal_sources = _legal_citations(call.name, data, mentioned)
        if legal_sources and call.name not in {
            "lookup_banking_term",
            "get_aml_rule_detail",
        }:
            citations.extend(legal_sources)
            continue

        source_type: Literal["db_analytics", "aml_rule", "banking_glossary"] = (
            "db_analytics"
        )
        source_id = f"{call.name}[{index}]"
        source = res.meta.source
        if call.name in {"get_aml_rule_detail", "list_aml_rules"}:
            source_type = "aml_rule"
            if isinstance(data.get("rule_id"), str):
                source_id = data["rule_id"]
        elif call.name == "lookup_banking_term":
            source_type = "banking_glossary"
            if isinstance(data.get("term_id"), str):
                source_id = data["term_id"]

        citations.append(
            ChatCitation(
                source_type=source_type,
                source_id=source_id,
                label=_LABELS.get(call.name, call.name)
                + (" (mô phỏng)" if source.startswith("mock:") else ""),
                reference=call.name if contains_pii(source) else source,
            )
        )
        if call.name in {"get_aml_rule_detail", "lookup_banking_term"}:
            ext_field = (
                "references" if call.name == "get_aml_rule_detail" else "external_refs"
            )
            for ref in _extract_external_refs(data.get(ext_field)):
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

    return blocks, dedup_citations, dedup_followups


def build_scope(executed: Sequence[ExecutedCall]) -> ChatDataScope | None:
    """Summarize the replay run, date range, and FX basis across executed tools."""
    if not executed:
        return None
    run_id: str | None = None
    calendar_mode: CalendarMode | None = None
    start_date: str | None = None
    end_date: str | None = None
    avail_start: str | None = None
    avail_end: str | None = None
    fx_version: str | None = None
    usd_basis = None
    is_mock = False

    for call in executed:
        meta = call.response.meta
        if meta.source.startswith("mock:"):
            is_mock = True
        if run_id is None and meta.run_id:
            run_id = meta.run_id
        if calendar_mode is None and meta.calendar_mode:
            calendar_mode = meta.calendar_mode
        if avail_start is None and meta.available_date_range:
            avail_start = meta.available_date_range.start_date.isoformat()
            avail_end = meta.available_date_range.end_date.isoformat()
        if fx_version is None and meta.fx_version:
            fx_version = meta.fx_version
        if usd_basis is None and meta.usd_basis:
            usd_basis = meta.usd_basis
        if start_date is None and isinstance(call.arguments.get("start_date"), str):
            start_date = call.arguments["start_date"]
        if end_date is None and isinstance(call.arguments.get("end_date"), str):
            end_date = call.arguments["end_date"]

    if not any((run_id, calendar_mode, start_date, avail_start, fx_version, is_mock)):
        return None
    return ChatDataScope(
        run_id=run_id,
        calendar_mode=calendar_mode,
        start_date=start_date,
        end_date=end_date,
        available_start_date=avail_start,
        available_end_date=avail_end,
        fx_version=fx_version,
        usd_basis=usd_basis,
        is_mock=is_mock,
    )


def summarize_args(
    name: str,
    arguments: Mapping[str, Any],
    result: ToolResponse,
    catalog: AssistantCatalog,
) -> str | None:
    """Short readable summary of validated tool arguments for the UI's work line."""
    parts: list[str] = []
    start = arguments.get("start_date")
    end = arguments.get("end_date")
    if isinstance(start, str) and isinstance(end, str):
        cal = arguments.get("calendar_mode")
        window = start if start == end else f"{start}..{end}"
        parts.append(f"{window} ({cal})" if isinstance(cal, str) else window)
    for key in (
        "group_by",
        "breakdown_by",
        "review_status",
        "payment_format",
        "currency",
        "category",
    ):
        val = arguments.get(key)
        if isinstance(val, str) and val and val != "all" and not contains_pii(val):
            parts.append(f"{key}={val}")
    if isinstance(arguments.get("top_k"), int):
        parts.append(f"top={arguments['top_k']}")
    rule_id = arguments.get("rule_id")
    if isinstance(rule_id, str):
        parts.append(
            f"rule={rule_id}" if rule_id in catalog.rule_ids else "rule=unknown"
        )
    ref = arguments.get("ref")
    if isinstance(ref, str) and LEGAL_REF.fullmatch(ref):
        parts.append(f"ref={ref}")
    if name == "lookup_banking_term":
        if result.status == "ok" and isinstance(result.data.get("term_id"), str):
            parts.append(f"term={result.data['term_id']}")
        elif isinstance(arguments.get("term"), str):
            term = arguments["term"]
            if not contains_pii(term) and len(term) <= 60:
                parts.append(f"term={term}")
    if name == "search_legal_articles":
        doc_id = arguments.get("doc_id")
        valid_docs = {d.doc_id for d in catalog.legal_documents}
        if isinstance(doc_id, str) and doc_id in valid_docs:
            parts.append(f"doc={doc_id}")
    return " · ".join(parts) if parts else None
