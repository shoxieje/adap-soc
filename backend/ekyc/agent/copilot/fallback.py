"""Deterministic keyword fallback and compact template renderer when the LLM is off.

This is the only keyword matching outside the deterministic input hard blocks:
a small table maps a reviewer message to at most two read-only tool calls with
default arguments, and renders a grounded Vietnamese summary from their results.
"""

import re
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any, Final, NamedTuple, get_args

from ekyc.agent.copilot.catalog import CopilotCatalog
from ekyc.agent.guardrails.wording import strip_accents
from ekyc.contracts.chatbot import CalendarMode, ToolResponse, VelocityRule

CAPABILITY_LINE: Final = (
    "Tôi là Trợ lý AML chỉ đọc, hỗ trợ tóm tắt cảnh báo, xem xu hướng, phân bổ theo kênh "
    "và tiền tệ, kiểm tra độ trôi mô hình (PSI) và mạng lưới cảnh báo, tra cứu quy chuẩn "
    "AML, thuật ngữ nghiệp vụ và văn bản pháp luật PCRT."
)

_MAX_CALLS: Final = 2
_VELOCITY_RULES: Final[frozenset[str]] = frozenset(get_args(VelocityRule))

LEGAL_REF: Final = re.compile(
    r"[A-Z][A-Z0-9_]+/D[0-9]+[a-z]?(?:/K[0-9]+(?:/P(?:dd|[a-z]))?)?",
    re.IGNORECASE,
)
_ISO_DATE: Final = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_ARTICLE: Final = re.compile(r"\b(?:dieu|article)\s+(\d{1,3}[a-z]?)\b")
_CLAUSE: Final = re.compile(r"\b(?:khoan|clause|paragraph)\s+(\d{1,3})\b")
_POINT: Final = re.compile(r"\b(?:điểm|diem|point)\s+([a-zđ])\b", re.IGNORECASE)
_EXPLICIT_RULE: Final = re.compile(
    r"\b(?:ma quy chuan(?: aml)?|quy chuan aml|luat aml|ma ly do|"
    r"(?:aml )?rule(?: code| id)?(?: named)?|reason code)"
    r"(?:\s*[:#]\s*|\s+)([a-z][a-z0-9_-]{1,63})(?![\w-])"
)
_EXPLICIT_RULE_SKIP: Final[frozenset[str]] = frozenset(
    {"shap", "aml", "nao", "cua", "va", "hay", "cho", "trong", "code", "id", "named"}
)
_LIST_RULES: Final = re.compile(
    r"\b(?:liet ke|danh sach|danh muc|tat ca|toan bo|list|catalog(?:ue)?|categories)\b.{0,50}"
    r"\b(?:quy chuan|luat toc do|aml rules?|rule codes?|rule categories|ma ly do)\b|"
    r"\b(?:what|which)\b.{0,25}\baml rule(?:s|\s+categories)\b"
)
_LIST_LEGAL: Final = re.compile(
    r"\b(?:van ban phap ly|van ban phap luat|legal documents?|legal texts?)\b"
)
_SEARCH_LEGAL: Final = re.compile(
    r"\b(?:dieu khoan|dieu luat|luat nao|quy dinh|co so phap ly|can cu phap ly|"
    r"legal articles?|legal provisions?)\b"
)
_EXPLAIN_WORD: Final = re.compile(
    r"\b(?:la gi|giai thich|dinh nghia|phan biet|khac (?:nhau|gi)|"
    r"what (?:is|does)|explain|define|difference between)\b"
)
_RANK_RULE: Final = re.compile(
    r"\b(?:nhieu nhat|noi bat nhat|xep hang|most frequent|leading|rank|top)\b"
)
_RULE_NOUN: Final = re.compile(
    r"\b(?:luat|quy chuan|rules?|ma ly do|shap|reason codes?)\b"
)

# Keyword table for the five analytics tools: (tool_name, keywords, multi_day_default).
_ANALYTICS_KEYWORDS: Final[tuple[tuple[str, tuple[str, ...], bool], ...]] = (
    (
        "get_aml_drift_and_network_overview",
        (
            "drift",
            "psi",
            "troi mo hinh",
            "cum canh bao",
            "ban do mang luoi",
            "mang luoi",
            "network clusters",
            "clusters",
            "cluster",
        ),
        True,
    ),
    (
        "get_aml_trends",
        (
            "xu huong",
            "bien dong",
            "tang dot bien",
            "tang manh",
            "qua cac ngay",
            "trend",
            "trends",
            "spike",
        ),
        True,
    ),
    (
        "get_channel_and_currency_breakdown",
        (
            "kenh thanh toan",
            "kenh",
            "channel",
            "payment format",
            "tien te",
            "nguyen te",
            "cross-currency",
            "cross currency",
            "cheo tien te",
            "currency",
            "currencies",
        ),
        False,
    ),
    (
        "get_aml_summary",
        (
            "tom tat",
            "tong hop",
            "summary",
            "summarize",
            "bao nhieu canh bao",
            "may alert",
            "canh bao aml",
            "canh bao rua tien",
            "check_error",
            "co du lieu canh bao",
            "ho so dang mo",
            "aml alerts",
            "flagged volume",
        ),
        False,
    ),
)

_GENERIC_GLOSSARY_SKIP: Final[frozenset[str]] = frozenset(
    {"aml", "cccd", "kyc", "ekyc", "phong, chong rua tien"}
)


class PlannedCall(NamedTuple):
    name: str
    arguments: dict[str, Any]


def _mentioned(text: str, phrase: str) -> bool:
    needle = strip_accents(phrase)
    return bool(needle and re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", text))


def canonical_legal_ref(ref: str) -> str:
    head, _, rest = ref.partition("/")
    if not rest:
        return head.upper()
    return "/".join(
        [
            head.upper(),
            *(part[0].upper() + part[1:].lower() for part in rest.split("/")),
        ]
    )


def _dates_and_calendar(
    text: str,
    last_days: Mapping[CalendarMode, date],
    first_file_day: date | None,
) -> tuple[CalendarMode, list[date]]:
    dates: list[date] = []
    for raw in _ISO_DATE.findall(text):
        try:
            dates.append(date.fromisoformat(raw))
        except ValueError:
            continue
    file_last = last_days["file"]
    biz_last = last_days["business"]
    use_file = bool(re.search(r"\b(?:lich file|file calendar|file dates?)\b", text))
    use_biz = bool(
        re.search(r"\b(?:lich nghiep vu|business calendar|business dates?)\b", text)
    )
    calendar: CalendarMode = "business"
    if use_file:
        calendar = "file"
    elif dates and not use_biz:
        first, last = min(dates), max(dates)
        in_file_year = first.year == file_last.year != biz_last.year
        in_file_only = False
        if first_file_day is not None:
            biz_first = first_file_day + (biz_last - file_last)
            in_file_only = first_file_day <= first <= last <= file_last and not (
                biz_first <= first <= last <= biz_last
            )
        if in_file_year or in_file_only:
            calendar = "file"
    return calendar, dates


def _date_args(
    calendar: CalendarMode,
    dates: list[date],
    last_days: Mapping[CalendarMode, date],
    first_file_day: date | None,
    *,
    multi_day: bool,
) -> dict[str, str]:
    last = last_days[calendar]
    if dates:
        start, end = min(dates), max(dates)
    elif multi_day:
        if first_file_day is not None:
            offset = last_days["business"] - last_days["file"]
            start = (
                first_file_day + offset if calendar == "business" else first_file_day
            )
        else:
            start = last - timedelta(days=6)
        end = last
    else:
        start = end = last
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "calendar_mode": calendar,
    }


def _match_legal(query: str, text: str, catalog: CopilotCatalog) -> PlannedCall | None:
    if direct := re.search(
        rf"(?<![\w/]){LEGAL_REF.pattern}(?![\w/])", query, re.IGNORECASE
    ):
        return PlannedCall("get_legal_article", {"ref": canonical_legal_ref(direct[0])})

    matched_docs = [
        doc.doc_id
        for doc in catalog.legal_documents
        if any(_mentioned(text, alias) for alias in doc.aliases)
    ]
    doc_id = matched_docs[0] if len(matched_docs) == 1 else None
    article = _ARTICLE.search(text)
    if article and doc_id:
        ref = f"{doc_id}/D{article[1]}"
        if clause := _CLAUSE.search(text):
            ref += f"/K{clause[1]}"
            if point := _POINT.search(query):
                letter = point[1].lower()
                ref += f"/P{'dd' if letter == 'đ' else letter}"
        return PlannedCall("get_legal_article", {"ref": ref})

    if _LIST_LEGAL.search(text):
        return PlannedCall("list_legal_documents", {})

    if _SEARCH_LEGAL.search(text):
        # Prefer a glossary term or the cleaned topic phrase for corpus search.
        topic = next(
            (
                alias
                for alias in catalog.glossary_aliases
                if strip_accents(alias) not in _GENERIC_GLOSSARY_SKIP
                and _mentioned(text, alias)
            ),
            None,
        )
        search_q = (topic or query.strip(" ?!.,:"))[:200]
        if search_q:
            args: dict[str, Any] = {"query": search_q}
            if doc_id:
                args["doc_id"] = doc_id
            return PlannedCall("search_legal_articles", args)
    return None


def _rule_category(text: str) -> str:
    if re.search(r"\b(?:model_reason|ma ly do|shap)\b", text):
        return "model_reason"
    if re.search(r"\b(?:velocity|luat toc do)\b", text):
        return "velocity"
    if re.search(r"\b(?:policy|chinh sach)\b", text):
        return "policy"
    if re.search(r"\b(?:drift|psi)\b", text):
        return "drift"
    if re.search(r"\b(?:network|mang luoi)\b", text):
        return "network"
    return "all"


def plan_fallback(
    query: str,
    *,
    last_days: Mapping[CalendarMode, date],
    first_file_day: date | None,
    catalog: CopilotCatalog,
) -> list[PlannedCall]:
    """Map a reviewer message to at most two read-only tool calls with default arguments."""
    text = strip_accents(query)
    if not text:
        return []

    calendar, dates = _dates_and_calendar(text, last_days, first_file_day)
    calls: list[PlannedCall] = []

    def add(name: str, arguments: dict[str, Any]) -> None:
        if len(calls) < _MAX_CALLS and all(
            not (c.name == name and c.arguments == arguments) for c in calls
        ):
            calls.append(PlannedCall(name, arguments))

    # 1. Legal lookup / list / search
    if legal := _match_legal(query, text, catalog):
        add(legal.name, legal.arguments)
        return calls

    # 2. Rule catalog list
    listing_rules = bool(_LIST_RULES.search(text) and not _RANK_RULE.search(text))
    if listing_rules:
        add("list_aml_rules", {"category": _rule_category(text)})
        return calls

    # 3. Explicit rule codes (or velocity-rule trend when trend words are present)
    rule_ids = [code for code in catalog.rule_ids if _mentioned(text, code)]
    if not rule_ids:
        if explicit := _EXPLICIT_RULE.search(text):
            token = explicit[1]
            code = token.upper()
            if token not in _EXPLICIT_RULE_SKIP and (
                re.search(r"[_0-9-]", token)
                or re.search(rf"(?<![\w-]){re.escape(code)}(?![\w-])", query)
            ):
                rule_ids.append(code)

    wants_trend = any(
        _mentioned(text, kw) for kw in ("xu huong", "trend", "trends", "qua cac ngay")
    )
    if rule_ids and wants_trend and rule_ids[0] in _VELOCITY_RULES:
        args = _date_args(calendar, dates, last_days, first_file_day, multi_day=True)
        add(
            "get_aml_trends",
            {**args, "group_by": "velocity_rule", "rule_id": rule_ids[0]},
        )
        return calls

    # 4. Ranking of top rules
    if _RANK_RULE.search(text) and _RULE_NOUN.search(text) and not rule_ids:
        args = _date_args(calendar, dates, last_days, first_file_day, multi_day=True)
        if (
            wants_trend
            or _mentioned(text, "tang dot bien")
            or _mentioned(text, "spike")
        ):
            add("get_aml_trends", args)
        add("get_top_flagged_rules", args)
        return calls

    # 5. Direct rule detail (unless the query asks about a date's alerts with CHECK_ERROR)
    if rule_ids and not (dates and rule_ids == ["CHECK_ERROR"]):
        for code in rule_ids[:_MAX_CALLS]:
            add("get_aml_rule_detail", {"rule_id": code})
        return calls

    # 6. Glossary alias when asking for a definition/comparison
    matched_glossary = next(
        (
            alias
            for alias in catalog.glossary_aliases
            if strip_accents(alias) not in _GENERIC_GLOSSARY_SKIP
            and _mentioned(text, alias)
        ),
        None,
    )
    if matched_glossary and _EXPLAIN_WORD.search(text) and not dates:
        add("lookup_banking_term", {"term": catalog.glossary_names[matched_glossary]})
        return calls

    # 7. Analytics keyword table
    for tool_name, keywords, multi_day in _ANALYTICS_KEYWORDS:
        if any(_mentioned(text, kw) for kw in keywords):
            args = _date_args(
                calendar, dates, last_days, first_file_day, multi_day=multi_day
            )
            add(tool_name, args)
            if len(calls) >= _MAX_CALLS:
                return calls
            break

    # 8. Fallback glossary match even without explicit "là gì"
    if not calls and matched_glossary:
        add("lookup_banking_term", {"term": catalog.glossary_names[matched_glossary]})

    return calls


# ---- Compact deterministic template renderer -------------------------------------------


def _render_one(name: str, result: ToolResponse) -> str:
    data = result.data
    if result.status == "empty":
        parts = [
            result.meta.note or "Không có dữ liệu replay cho khoảng thời gian yêu cầu."
        ]
        if avail := result.meta.available_date_range:
            parts.append(
                f"Phạm vi dữ liệu hiện có: từ {avail.start_date.isoformat()} "
                f"đến {avail.end_date.isoformat()}."
            )
        return " ".join(parts)

    if result.status == "not_found":
        msg = "Không tìm thấy mục phù hợp trong danh mục."
        if name == "get_aml_rule_detail" and isinstance(data.get("error"), str):
            msg = data["error"]
        refs = data.get("suggested_refs")
        if isinstance(refs, list) and refs:
            msg += f" Gợi ý gần nhất: {', '.join(str(r) for r in refs[:3])}."
        return msg

    if result.status != "ok":
        return "Hiện chưa thể đọc dữ liệu từ công cụ."

    if name == "get_aml_summary":
        dr = data.get("date_range") or {}
        start, end = dr.get("start_date"), dr.get("end_date")
        period = f"Ngày {start}" if start and start == end else f"Từ {start} đến {end}"
        parts = [
            f"{period} ghi nhận **{data['total_alerts']}** cảnh báo AML "
            f"(**{data['flagged_transaction_count']}** giao dịch bị gắn cờ, tỷ lệ cảnh báo "
            f"**{data['alert_rate_pct']}%**, ước tính **{data['flagged_volume_usd_estimate_fx_v1']} USD** theo fx_v1)."
        ]
        rev = data.get("review_status_breakdown") or {}
        out = data.get("reviewer_outcome_breakdown") or {}
        parts.append(
            f"Trạng thái thẩm định: đang mở (open) **{rev.get('open', 0)}**, "
            f"đang thẩm định (in_review) **{rev.get('in_review', 0)}**, "
            f"đã quyết định (decided) **{rev.get('decided', 0)}** "
            f"(GREEN bỏ qua: **{out.get('GREEN_dismiss', 0)}**, "
            f"AMBER theo dõi: **{out.get('AMBER_watch', 0)}**, "
            f"RED khoá: **{out.get('RED_lock', 0)}**)."
        )
        if data.get("check_error_alerts"):
            parts.append(
                f"Số cảnh báo lỗi `CHECK_ERROR`: **{data['check_error_alerts']}**."
            )
        return " ".join(parts)

    if name == "get_aml_trends":
        pc = data.get("period_change_summary") or {}
        parts = [
            f"Xu hướng từ {pc.get('first_date')} đến {pc.get('last_date')}: "
            f"chênh lệch **{pc.get('count_delta')}** cảnh báo"
        ]
        if pc.get("count_delta_pct") is not None:
            parts[0] += f" (**{pc['count_delta_pct']}%**)"
        parts[0] += "."
        series = data.get("series") or []
        if series:
            peak = max(
                series,
                key=lambda row: (
                    row.get("alert_count")
                    if row.get("alert_count") is not None
                    else (row.get("alerts_touching_count") or 0)
                ),
            )
            cnt = (
                peak.get("alert_count")
                if peak.get("alert_count") is not None
                else peak.get("alerts_touching_count")
            )
            dim = peak.get("dimension_value")
            dim_note = f" ({dim})" if dim and dim != "ALL" else ""
            parts.append(
                f"Mốc cao nhất vào ngày {peak.get('date')}{dim_note} với **{cnt}** cảnh báo."
            )
        return " ".join(parts)

    if name == "get_top_flagged_rules":
        parts = [
            f"Tổng số cảnh báo được phân tích: **{data['total_alerts_analyzed']}**."
        ]
        vel = data.get("velocity_rules_ranking") or []
        if vel:
            top = vel[0]
            parts.append(
                f"Luật tốc độ nổi bật nhất là `{top['rule_id']}` với **{top['alert_count']}** cảnh báo "
                f"(**{top['share_of_alerts_pct']}%**)."
            )
        shap = data.get("shap_reasons_ranking") or []
        if shap:
            top_s = shap[0]
            parts.append(
                f"Mã lý do SHAP nổi bật nhất là `{top_s['reason_code']}` với **{top_s['alert_count']}** cảnh báo."
            )
        return " ".join(parts)

    if name == "get_channel_and_currency_breakdown":
        parts = [
            f"Tổng giao dịch bị gắn cờ: **{data['total_flagged_transactions']}**, "
            f"giao dịch chéo tiền tệ: **{data['cross_currency_transactions']}** "
            f"(**{data['cross_currency_share_pct']}%**)."
        ]
        fmts = data.get("by_payment_format") or []
        if fmts:
            top_f = fmts[0]
            parts.append(
                f"Kênh nổi bật nhất là **{top_f['payment_format']}** với "
                f"**{top_f['flagged_transaction_count']}** giao dịch (**{top_f['share_of_flagged_txns_pct']}%**)."
            )
        curs = data.get("by_currency") or []
        if curs:
            top_c = ", ".join(
                f"{row['currency']} ({row['amount_usd_estimate_fx_v1']} USD fx_v1)"
                for row in curs[:3]
            )
            parts.append(f"Nguyên tệ hàng đầu: {top_c}.")
        return " ".join(parts)

    if name == "get_aml_drift_and_network_overview":
        net = data.get("open_network_summary") or {}
        flagged_days = [
            f"{d['date']} (PSI **{d['score_psi']}**)"
            for d in (data.get("drift_days") or [])
            if d.get("flagged")
        ]
        drift_note = (
            f"Phát hiện drift vượt ngưỡng PSI **{data['psi_threshold']}** vào: {', '.join(flagged_days)}."
            if flagged_days
            else f"Không có ngày nào vượt ngưỡng PSI **{data['psi_threshold']}**."
        )
        net_note = (
            f"Mạng lưới cảnh báo đang mở có **{net.get('open_alerts_total', 0)}** cảnh báo, "
            f"**{net.get('cluster_count', 0)}** cụm (**{net.get('multi_account_clusters', 0)}** cụm nhiều tài khoản)."
        )
        top_clusters = net.get("top_clusters") or []
        if top_clusters:
            top = top_clusters[0]
            reasons = ", ".join(top.get("top_reason_codes") or [])
            net_note += (
                f" Cụm điểm cao nhất đạt **{top.get('max_score')}** "
                f"(USD ước tính **{top.get('total_amount_usd_estimate_fx_v1')}** fx_v1"
                + (f", lý do: {reasons}" if reasons else "")
                + ")."
            )
        return f"{drift_note} {net_note}"

    if name == "list_aml_rules":
        rules = data.get("rules") or []
        codes = ", ".join(f"`{r['rule_id']}`" for r in rules[:10])
        return f"Danh mục có **{data['count']}** quy chuẩn AML: {codes}."

    if name == "get_aml_rule_detail":
        parts = [f"**{data['rule_id']}** ({data['name_vi']}): {data['exact_logic']}"]
        params = data.get("parameters") or {}
        if "c1_threshold" in params:
            parts.append(
                f"Ngưỡng `c1_threshold` hiện tại: **{params['c1_threshold']}**."
            )
        parts.append(str(data.get("reviewer_guidance") or ""))
        return " ".join(p for p in parts if p)

    if name == "lookup_banking_term":
        parts = [
            f"**{data['term_vi']}** ({data['term_en']}): {data['definition_vi']}",
            str(data.get("relevance_in_system") or ""),
        ]
        if rel := data.get("related_rule_ids"):
            parts.append(f"Quy chuẩn liên quan: {', '.join(f'`{r}`' for r in rel)}.")
        return " ".join(p for p in parts if p)

    if name == "get_legal_article":
        return (
            f"**{data['ref']}** ({data['doc_number']} — {data['heading']}, hiệu lực từ "
            f"{data['effective_from']}): nguyên văn điều khoản được hiển thị bên dưới."
        )

    if name == "search_legal_articles":
        results = data.get("results") or []
        if not results:
            return "Không tìm thấy điều khoản pháp luật khớp yêu cầu."
        top = results[0]
        return (
            f"Tìm thấy **{data['total_matches']}** điều khoản khớp; nổi bật là "
            f"**{top['ref']}** ({top['doc_number']} — {top['heading']}). "
            "Nguyên văn các điều khoản được hiển thị bên dưới."
        )

    if name == "list_legal_documents":
        docs = data.get("documents") or []
        listed = "; ".join(f"{d['doc_number']} ({d['doc_id']})" for d in docs)
        return f"Hệ thống hiện có **{data['count']}** văn bản pháp lý: {listed}."

    return CAPABILITY_LINE


def render_fallback_answer(executed: Sequence[tuple[str, ToolResponse]]) -> str:
    """Render a compact, grounded Vietnamese answer from executed tool responses."""
    if not executed:
        return CAPABILITY_LINE
    ok_parts = [_render_one(name, res) for name, res in executed if res.status == "ok"]
    if ok_parts:
        return "\n\n".join(ok_parts)
    return "\n\n".join(_render_one(name, res) for name, res in executed)
