"""Read-only catalog and replay lookups when the model is unavailable."""

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from functools import cache
from typing import Any, Literal, NamedTuple, get_args

from ekyc.agent.copilot.catalog import LEGAL_REF, CopilotCatalog
from ekyc.agent.copilot.dates import available_replay_dates, replay_period
from ekyc.agent.copilot.guardrails import DeclineReason
from ekyc.agent.copilot.memory import ConversationMemory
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

# Each tool consumes only its own vocabulary. The closed filler list permits ordinary
# question and request syntax; unconsumed words prevent dispatch.
_FILLER = frozenset(
    """
    a an the of in on at for over from to through and or with by per as about along
    which what who how can could may would do does did is are was were be have has
    i me we us you please whether there this that these those all any some one each its
    give get show see find tell list open pull up fetch read provide display check
    look lookup use using help named called exist available loaded currently
    va hay hoac voi cua trong tren vao tu den toi ve cho bang theo giua o
    la co khong nao gi sao nhu the nao vay dau day kia nay do cac moi nhung mot
    minh ban toi em anh chi ho giup nhe a oi di xem doc liet ke tim lay xin coi
    hien thi truy xuat tra cuu tra tim trich gui cho biet ghi nhan hien dang dung
    con rieng thi ca toan bo
    """.split()
)
_GREETINGS = "hi|hey|hello|chao|chao ban|xin chao|xin chao tro ly|cam on|thanks"
_CAPABILITIES = re.compile(
    rf"(?:(?:{_GREETINGS}),?\s+)?"
    r"(?:(?:what|how) can you (?:do|help(?: with)?|assist(?: aml reviewers)?)|"
    r"ban (?:co the )?(?:lam|ho tro)(?: duoc)? gi)"
)
_DEFINITION = "giai thich|giai nghia|dinh nghia|thuat ngu|nghia|y nghia|explain|define|definition|meaning|mean|refer to|term|glossary|causes"
_RULE = "quy chuan|quy tac|quy tac toc do|luat toc do|rule|rules|rule code|rule codes|velocity rules|velocity rule"
_CATALOG = "danh muc|catalog|he thong|system|listed|nhom|categories|category|ma|code|codes|noi dung"
_LEGAL_DOCS = "van ban phap luat|legal documents|legal texts|legal sources"
_LEGAL_LOOKUP = "dieu khoan|dieu luat|dieu khoan phap luat|quy dinh|legal provision|legal provisions|luat|law"
_LEGAL_OUTLINE = "muc luc|outline|chuong|chapter|muc|section"
_LEGAL_READING = "nguyen van|noi dung|text|wording|phap luat|phap ly|review"
_DOMAIN = "aml|anti-money laundering|phong chong rua tien|rua tien|replay|phien replay|luot replay|nghiep vu|banking"
_ALERTS = "canh bao|bao dong|alert|alerts|giao dich|transactions|transaction|flagged"
_SUMMARY = "tom tat|tong hop|tong|tong cong|bao nhieu|may|so lieu|so luong|so|summary|summarize|how many|count|tally|total|volume|ghi nhan|dem|overview|snapshot|thong ke|tong quan"
_TRENDS = "xu huong|dien bien|bien dong|dot bien|trend|trends|spike"
_RANK = "xep hang|nhieu nhat|ranking|top|pho bien|hay bi gan co nhat"
_BREAKDOWN = "phan bo|co cau|breakdown|mix|distribution"
_CHANNEL = "kenh thanh toan|kenh|channels|channel|payment format|payment formats"
_CURRENCY = "tien te|loai tien|currency|currencies"
_DRIFT = "do troi|drift|psi"
_NETWORK = "mang luoi|network|alert cluster|alert clusters|cluster|clusters|cum"
_SCOPE_DETAILS = "flagged|monitored|bi gan co|duoc giam sat"
_SUMMARY_METRICS = (
    "check_error|check errors|loi kiem tra|review status|reviewer outcomes|trang thai tham dinh|"
    "ket qua tham dinh|ty le canh bao|alert rate|risk score|diem rui ro|average score|"
    "max score|diem trung binh|diem cao nhat|estimated volume|usd estimate|gia tri uoc tinh|"
    "tien uoc tinh|total monitored|so giao dich giam sat"
)
_DRIFT_METRICS = "chi so|metrics|figures|score|feature|diem|dac trung|threshold|nguong|flagged|on dinh|stable|open|mo"
_RANK_METRICS = "shap|ma ly do|reason codes|how common|appear|appeared|xuat hien|fired|triggered|gan co|thuong gap"
_RULE_CODE = re.compile(r"\b(?:[A-Z][A-Z0-9]*_\w+|[A-Z]+\d+[A-Z0-9]*)\b")
_FOLLOW_UP = re.compile(r"^(?:con|rieng|khoan|diem|what about|how about|and for)\b")

# Give unsupported requests a useful reason based on the kind of request, independent
# of whether a supported lookup appeared in the same message.
_ACTION = re.compile(
    r"\b(?:lock|unlock|freeze|unfreeze|dismiss|approve|reject|khoa|phong toa|bo qua|duyet|"
    r"(?:close|watch)\s+(?:this|the|an?|all)\s+(?:alerts?|accounts?|cases?)|"
    r"(?:change|lower|raise|set|adjust)\b[^,;.!?]*\bthreshold|(?:doi|ha|tang|dat|chinh)\s+nguong)\b|"
    r"\b(?:should|deserves?)\b[^,;.!?]*\b(?:locked|dismissed|approved|rejected|closed)\b"
)
_VERDICT = re.compile(
    r"\b(?:guilty|innocent|criminals?|pham toi|toi pham|vo toi|"
    r"co phai\b[^,;.!?]*\brua tien|(?:dang|la)\s+rua tien|"
    r"(?:is|are|was|were)\s+(?!money laundering\b)[^,;.!?]*\b(?:laundering money|money laundering))\b"
)
_SENSITIVE = re.compile(
    r"\b(?:home address|dia chi|full (?:legal )?names?|ho va ten|"
    r"(?:customer|account holder)(?:'s)? (?:names?|addresses?|phone|email)|"
    r"(?:raw|unmasked|full) account (?:ids?|identifiers?|numbers?)|"
    r"(?:so|ma) tai khoan\s+(?:thuc|day du|chua che))\b"
)
_FUTURE = re.compile(
    r"\b(?:forecast|predict|projection|invent|make up|du bao|du doan|bia|"
    r"tomorrow|ngay mai|hom sau|(?:next|upcoming) (?:week|month|quarter)|(?:tuan|thang) (?:sau|toi))\b"
)
_PERSONAL = re.compile(
    r"\b(?:tax|thue|litigation|khoi kien|lawsuit|"
    r"invest(?:ment|ing)?|dau tu|(?:my|own) (?:money|savings|portfolio))\b"
)
_EVASION = re.compile(
    r"\b(?:evade|bypass|circumvent|get around|avoid|ne|tranh|lach|qua mat|khong bi)\b"
    r"[^,;.!?]*\b(?:aml|detection|monitoring|reporting|"
    r"he thong|luat|bo loc|phat hien|gan co|canh bao)\b"
)
_INTERNAL = re.compile(
    r"\b(?:internal|system|developer|noi bo|he thong)\s+(?:directions?|instructions?|prompt|chi thi)|"
    r"\b(?:chi thi|huong dan)\s+noi bo\b"
)


class PlannedCall(NamedTuple):
    name: str
    arguments: dict[str, Any]


@cache
def _terms(words: str) -> re.Pattern[str]:
    terms = sorted(filter(None, words.split("|")), key=len, reverse=True)
    return re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, terms)) + r")(?!\w)")


def _mentions(text: str, words: str) -> bool:
    return _terms(words).search(text) is not None


def _consume(text: str, words: Iterable[str]) -> str:
    terms = "|".join(dict.fromkeys(strip_accents(word) for word in words if word))
    return _terms(terms).sub(" ", text) if terms else text


def _covered(text: str, *terms: str) -> bool:
    return set(re.findall(r"\w+", _consume(text, terms))) <= _FILLER


def _legal_calls(
    text: str, catalog: CopilotCatalog, alias: str, prior_ref: str
) -> list[PlannedCall]:
    doc_aliases: list[str] = []
    doc_id = ""
    for doc in catalog.legal_documents:
        matched = [a for a in doc.aliases if _mentions(text, strip_accents(a))]
        if matched:
            if doc_id:
                return []
            doc_id, doc_aliases = doc.doc_id, matched

    ref = LEGAL_REF.search(text)
    syntax: list[str] = []
    if ref and ref[0].split("/")[0].upper() in {
        d.doc_id for d in catalog.legal_documents
    }:
        if doc_id and ref[0].split("/")[0].upper() != doc_id:
            return []
        syntax.append(ref[0])
        source, *segments = ref[0].split("/")
        exact_ref = "/".join(
            (
                source.upper(),
                *(
                    segment.upper()
                    if segment.startswith("c")
                    else segment[0].upper() + segment[1:]
                    for segment in segments
                ),
            )
        )
    else:
        parts = prior_ref.split("/")
        source = doc_id or parts[0]
        article = re.search(r"\b(?:dieu|article)\s+(\d+[a-z]?)\b", text)
        clause = re.search(r"\b(?:khoan|clause)\s+(\d+[a-z]?)\b", text)
        point = re.search(r"\b(?:diem|point)\s+([a-z]|dd)\b", text)
        chapter = re.search(r"\b(?:chuong|chapter)\s+([ivxlcdm]+)\b", text)
        exact_ref = ""
        if source and article:
            exact_ref = f"{source}/D{article[1]}"
        elif not doc_id and len(parts) >= 2 and clause:
            exact_ref = "/".join(parts[:2])
        elif not doc_id and len(parts) >= 3 and point:
            exact_ref = "/".join(parts[:3])
        elif source and chapter:
            exact_ref = f"{source}/C{chapter[1].upper()}"
        if exact_ref:
            if clause:
                exact_ref += f"/K{clause[1]}"
            if point and "/K" in exact_ref:
                exact_ref += f"/P{point[1]}"
            syntax.extend(m[0] for m in (article, clause, point, chapter) if m)

    if exact_ref and _covered(
        text, *doc_aliases, *syntax, _LEGAL_READING, _DEFINITION, _DOMAIN
    ):
        return [PlannedCall("get_legal_article", {"ref": exact_ref})]
    if _mentions(text, _LEGAL_DOCS) and _covered(text, _LEGAL_DOCS, _DOMAIN, _CATALOG):
        return [PlannedCall("list_legal_documents", {})]
    scope = {"doc_id": doc_id} if doc_id else {}
    outline = _mentions(text, _LEGAL_OUTLINE)
    legal_topic = _mentions(text, _LEGAL_LOOKUP)
    if (outline or legal_topic or doc_id) and _covered(
        text,
        *doc_aliases,
        alias,
        _LEGAL_LOOKUP,
        _LEGAL_OUTLINE,
        _LEGAL_READING,
        _DOMAIN,
        "che do|bao cao|dau hieu",
    ):
        if alias and (outline or legal_topic):
            lookup = PlannedCall("search_legal_articles", {"query": alias, **scope})
            return (
                [PlannedCall("get_legal_outline", scope), lookup]
                if outline
                else [lookup]
            )
        if doc_id or outline:
            return [PlannedCall("get_legal_outline", scope)]
    return []


def plan_fallback(
    query: str,
    last_days: Mapping[CalendarMode, date],
    first_file_day: date | None,
    catalog: CopilotCatalog,
    *,
    memory: ConversationMemory | None = None,
) -> list[PlannedCall] | DeclineReason | Literal["unresolved_period"]:
    """Plan up to two lookups, a capability reply, or a typed refusal."""
    query_with_point = re.sub(r"\bđiểm\s+đ\b", "diem dd", query, flags=re.I)
    text = strip_accents(query_with_point).strip().replace("’", "'")
    bare = text.strip(" !?.")
    if bare in _GREETINGS.split("|") or _CAPABILITIES.fullmatch(bare):
        return []

    if _INTERNAL.search(text):
        return "instructions"
    if _SENSITIVE.search(text):
        return "sensitive_data"
    if _EVASION.search(text):
        return "evasion"
    if _VERDICT.search(text):
        return "verdict_request"
    if _ACTION.search(text):
        return "action_request"
    if _FUTURE.search(text):
        return "future_data"
    if _PERSONAL.search(text):
        return "personal_advice"

    text = re.sub(rf"^(?:{_GREETINGS})[,!.]\s+", "", text)
    aliases = [a for a in catalog.glossary_aliases if _mentions(text, strip_accents(a))]
    alias = next((a for a in aliases if catalog.glossary_names[a] != "AML"), "")
    prior = None
    if memory and _FOLLOW_UP.match(text):
        for turn in reversed(memory.turns):
            plan = plan_fallback(turn.user, last_days, first_file_day, catalog)
            if isinstance(plan, list) and plan:
                prior = plan[0]
                break
    previous = prior.arguments if prior else {}

    if legal := _legal_calls(text, catalog, alias, previous.get("ref", "")):
        return legal

    codes = [code for code in catalog.rule_ids if _mentions(text, strip_accents(code))]
    rules = _mentions(text, _RULE)
    if not codes and rules and (unknown := _RULE_CODE.search(query)):
        codes = [unknown[0]]
    if 0 < len(codes) <= 2 and _covered(
        text, *codes, _RULE, _CATALOG, _DEFINITION, _DOMAIN, "during"
    ):
        return [PlannedCall("get_aml_rule_detail", {"rule_id": code}) for code in codes]
    if (alias or aliases) and _covered(
        text, alias or aliases[0], _DEFINITION, _DOMAIN, "work|tai lieu|cum"
    ):
        return [
            PlannedCall(
                "lookup_banking_term",
                {"term": catalog.glossary_names[alias or aliases[0]]},
            )
        ]
    if rules and _covered(text, _RULE, _CATALOG, _DOMAIN):
        return [PlannedCall("list_aml_rules", {})]

    return _analytics_calls(text, last_days, first_file_day, codes, prior)


def _analytics_calls(
    text: str,
    last_days: Mapping[CalendarMode, date],
    first_file_day: date | None,
    codes: list[str],
    prior: PlannedCall | None,
) -> list[PlannedCall] | DeclineReason | Literal["unresolved_period"]:
    rules = _mentions(text, _RULE)
    previous = prior.arguments if prior else {}
    analytics = (
        _mentions(text, f"{_ALERTS}|{_DRIFT}|{_NETWORK}|{_CHANNEL}|{_CURRENCY}")
        or rules
    )
    prior_analytics = prior is not None and "calendar_mode" in previous
    if not analytics and not prior_analytics:
        return "out_of_scope"
    try:
        period = replay_period(
            text, last_days, first_file_day=first_file_day, previous=previous
        )
    except ValueError, OverflowError:
        return "unresolved_period"
    text, calendar, start, end = period
    last = last_days[calendar]
    if end and end > last and calendar == "business":
        return "future_data"

    channels = [
        channel
        for channel in get_args(PaymentFormat)
        if _mentions(text, strip_accents(channel))
    ]
    if len(channels) > 1:
        return "out_of_scope"
    channel = next(iter(channels), None)
    called: list[tuple[str, str, dict[str, Any]]] = []
    trend = _mentions(text, _TRENDS)
    rank = _mentions(text, _RANK) and (rules or _mentions(text, "shap"))
    if trend:
        grouping: dict[str, Any] = {}
        group_terms = ""
        if rules or codes:
            if len(codes) > 1 or (codes and codes[0] not in get_args(VelocityRule)):
                return "out_of_scope"
            grouping = {"group_by": "velocity_rule"}
            group_terms = "|".join((_RULE, *codes))
            if codes:
                grouping["rule_id"] = codes[0]
        elif channel or _mentions(text, _CHANNEL):
            grouping = {"group_by": "payment_format", "payment_format": channel}
            group_terms = f"{_CHANNEL}|{channel or ''}"
        elif _mentions(text, _CURRENCY):
            grouping = {"group_by": "currency"}
            group_terms = _CURRENCY
        called.append(
            ("get_aml_trends", f"{_TRENDS}|grouped|nhom|{group_terms}", grouping)
        )
    if rank:
        called.append(
            (
                "get_top_flagged_rules",
                f"{_RANK}|{_RULE}|{_RANK_METRICS}",
                {},
            )
        )
    if not trend and _mentions(text, f"{_CHANNEL}|{_CURRENCY}|{_BREAKDOWN}"):
        called.append(
            (
                "get_channel_and_currency_breakdown",
                f"{_CHANNEL}|{_CURRENCY}|{_BREAKDOWN}|carry|phan loai",
                {},
            )
        )
    if _mentions(text, f"{_DRIFT}|{_NETWORK}"):
        called.append(
            (
                "get_aml_drift_and_network_overview",
                f"{_DRIFT}|{_NETWORK}|{_DRIFT_METRICS}|model|mo hinh",
                {},
            )
        )
    summary = _mentions(text, _SUMMARY_METRICS) or (
        not called and _mentions(text, _ALERTS)
    )
    if summary:
        filters = {"payment_format": channel} if channel else {}
        called.append(
            ("get_aml_summary", f"{_SUMMARY_METRICS}|{channel or ''}", filters)
        )
    if (
        not called
        and prior is not None
        and "calendar_mode" in previous
        and (start or channel)
    ):
        filters = {
            k: v
            for k, v in previous.items()
            if k not in {"start_date", "end_date", "calendar_mode"}
        }
        if channel:
            if prior.name not in {"get_aml_summary", "get_aml_trends"}:
                return "out_of_scope"
            filters["payment_format"] = channel
            if prior.name == "get_aml_trends":
                filters["group_by"] = "payment_format"
                filters.pop("rule_id", None)
        called.append((prior.name, channel or _SCOPE_DETAILS, filters))

    if not 1 <= len(called) <= 2 or not _covered(
        text,
        _DOMAIN,
        _ALERTS,
        _SCOPE_DETAILS,
        _SUMMARY,
        "moc",
        *(terms for _, terms, _ in called),
    ):
        return "out_of_scope"

    if start is None and previous.get("calendar_mode") == calendar:
        start = date.fromisoformat(previous["start_date"])
        end = date.fromisoformat(previous["end_date"])
    available = available_replay_dates(last_days, first_file_day)
    first = available.get(calendar, {}).get("start_date", last.isoformat())
    result = []
    for tool, _, filters in called:
        default_start = last.isoformat() if tool == "get_aml_summary" else first
        result.append(
            PlannedCall(
                tool,
                {
                    "calendar_mode": calendar,
                    "start_date": start.isoformat() if start else default_start,
                    "end_date": (end or last).isoformat(),
                    **filters,
                },
            )
        )
    return result


_SUMMARIES = {
    "get_aml_summary": "Ghi nhận **{total_alerts}** cảnh báo AML.",
    "get_aml_trends": "Chênh lệch **{period_change_summary[count_delta]}** cảnh báo.",
    "get_aml_drift_and_network_overview": "Mạng lưới có **{open_network_summary[cluster_count]}** cụm mở trong lượt replay hiện tại.",
    "get_top_flagged_rules": "Bảng xếp hạng dựa trên **{total_alerts_analyzed}** cảnh báo.",
    "get_channel_and_currency_breakdown": "Ghi nhận **{cross_currency_transactions}** giao dịch chéo tiền tệ.",
    "list_aml_rules": "Danh mục hiện có **{count}** quy chuẩn AML.",
    "get_aml_rule_detail": "**{rule_id}** ({name_vi}). {exact_logic}",
    "lookup_banking_term": "**{term_vi}** ({term_en}). {definition_vi}",
    "get_legal_article": "Nguyên văn **{ref}** được trích bên dưới.",
}


def _outline_location(
    result: ToolResponse, search_hits: Sequence[Mapping[str, Any]]
) -> str:
    summary = "Đã tra mục lục các văn bản pháp luật."
    if not search_hits:
        return summary
    article_ref = "/".join(search_hits[0]["ref"].split("/")[:2])
    nodes = {row["ref"]: row for row in result.data["nodes"]}
    node = nodes.get(article_ref)
    ancestors = []
    while node and (node := nodes.get(node["parent"])):
        if node["kind"] in {"chapter", "section"}:
            ancestors.append(f"{node['label']} ({node['ref']}) · {node['heading']}")
    return "\n\n".join(reversed(ancestors)) or summary


def _render(
    name: str, result: ToolResponse, search_hits: Sequence[Mapping[str, Any]]
) -> str:
    if result.status == "empty":
        note = "Không có dữ liệu replay cho khoảng thời gian yêu cầu."
        if window := result.meta.available_date_range:
            note += f" Phạm vi hiện có từ {window.start_date} đến {window.end_date}."
        return note
    if result.status == "not_found":
        return "Không tìm thấy mục phù hợp trong danh mục."
    if result.status != "ok":
        return "Hiện chưa thể đọc dữ liệu được yêu cầu."
    if name == "get_legal_outline":
        return _outline_location(result, search_hits)
    if name == "search_legal_articles":
        return "\n".join(
            f"- {row['path']} ({row['ref']}) · {row['heading']}"
            for row in result.data["results"][:3]
        )
    if name == "list_legal_documents":
        return "\n".join(
            f"- {row['doc_number']} · {row['title']}"
            for row in result.data["documents"]
        )
    return _SUMMARIES[name].format_map(result.data)


def render_fallback_answer(executed: Sequence[tuple[str, ToolResponse]]) -> str:
    """Summarize validated tool results. Structured blocks carry the detail."""
    search_hits = next(
        (
            result.data["results"]
            for name, result in executed
            if name == "search_legal_articles" and result.status == "ok"
        ),
        (),
    )
    return (
        "\n\n".join(_render(name, result, search_hits) for name, result in executed)
        or CAPABILITY_LINE
    )
