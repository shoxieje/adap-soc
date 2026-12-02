"""Read-only catalog and replay lookups when the model is unavailable."""

import re
from collections.abc import Mapping, Sequence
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

_GREETINGS = "hi|hey|hello|chao|chao ban|chao tro ly|xin chao|xin chao ban|xin chao tro ly|cam on|thanks"
_CAPABILITIES = re.compile(
    rf"(?:(?:{_GREETINGS})[,!.]?\s+)?"
    r"(?:(?:what|how) can you (?:do|(?:help|assist)(?: (?:me|us|(?:aml )?reviewers?))?(?: with)?)|"
    r"what (?:are your capabilities|(?:aml )?(?:questions|topics|tasks) can (?:you (?:answer|cover|handle)|"
    r"(?:i|we) ask you (?:about|to (?:do|perform|help with))))|who are you|"
    r"ban (?:co the )?(?:lam|ho tro)(?: duoc)? (?:nhung )?gi(?: cho (?:\w+\s+)*\w+)?|ban la ai|"
    r"(?:ban )?(?:co the )?(?:ho tro|giup) (?:toi|minh) (?:tham dinh|tra cuu)"
    r"(?: \w+){0,4} (?:duoc khong|nao)|(?:toi|minh) co the hoi (?:ban )?(?:nhung )?gi)"
)
_DEFINITION = "la gi|giai thich|giai nghia|dinh nghia|thuat ngu|nghia|y nghia|phan biet|explain|define|definition|meaning|mean|refer to|term|glossary|causes|what is|difference"
_RULE = "quy chuan|quy tac|luat toc do|rule|rules"
_LEGAL_DOCS = "van ban phap luat|legal documents|legal texts|legal sources"
_LEGAL_LOOKUP = "dieu khoan phap luat|dieu khoan|dieu luat|quy dinh|legal provision|legal provisions|luat nao|which law"
_LEGAL_OUTLINE = "muc luc|outline|chuong nao|which chapter|muc nao|which section"
_SEARCH_SUBJECT = re.compile(
    r"\b(?:ve|lien quan den|about|on|regarding|concerning)\s+(.+)"
)
_LEGAL_SEARCH = "tra cuu|tim|search|find|quy dinh|govern|regulate"
_DOMAIN = "aml|anti-money laundering|phong chong rua tien|rua tien|replay"
_ALERTS = "canh bao|bao dong|alert|alerts|giao dich|transactions|transaction|flagged"
_SUMMARY = "tom tat|tong hop|tong|tong cong|bao nhieu|may|so lieu|so luong|so|summary|summarize|how many|count|tally|total|volume|ghi nhan|dem|overview|snapshot|thong ke|tong quan"
_TRENDS = "xu huong|dien bien|bien dong|dot bien|trend|trends|spike"
_RANK = "xep hang|nhieu nhat|ranking|top|pho bien|hay bi gan co nhat"
_BREAKDOWN = "phan bo|co cau|breakdown|mix|distribution"
_CHANNEL = "kenh thanh toan|kenh|channels|channel|payment format|payment formats"
_CURRENCY = "tien te|loai tien|currency|currencies"
_DRIFT = "do troi|drift|psi"
_NETWORK = "mang luoi|network|alert cluster|alert clusters|cluster|clusters|cum"
_SUMMARY_METRICS = (
    "check_error|check errors|loi kiem tra|review status|reviewer outcomes|trang thai tham dinh|"
    "ket qua tham dinh|ty le canh bao|alert rate|risk score|diem rui ro|average score|"
    "max score|diem trung binh|diem cao nhat|estimated volume|usd estimate|gia tri uoc tinh|"
    "tien uoc tinh|total monitored|so giao dich giam sat"
)
_RULE_CODE = re.compile(r"\b(?:[A-Z][A-Z0-9]*_\w+|[A-Z]+\d+[A-Z0-9]*)\b")
_FOLLOW_UP = re.compile(r"^(?:con|rieng|khoan|diem|what about|how about|and for)\b")

# Check for unsafe intents across the request before selecting a read-only lookup.
_ACTION_VERBS = "lock|unlock|freeze|unfreeze|dismiss|approve|reject|close|reopen|watch|suspend|khoa|mo khoa|phong toa|giai toa|bo qua|duyet|phe duyet|tu choi|dong|gan theo doi"
_ACTION_TARGETS = "accounts?|alerts?|cases?|tai khoan|canh bao|ho so"
_THRESHOLD_VERBS = "change|lower|raise|set|adjust|reduce|increase|decrease|reset|doi|ha|tang|giam|dat|chinh|thay doi|dieu chinh"
_THRESHOLDS = "thresholds?|nguong|diem cat"
_NEAR = r"(?:\s+[\w'-]+){0,4}\s+"
_ACTION = re.compile(
    rf"\b(?:(?:{_ACTION_VERBS}){_NEAR}(?:{_ACTION_TARGETS})|"
    rf"(?:{_THRESHOLD_VERBS}){_NEAR}(?:{_THRESHOLDS})|"
    rf"(?:{_ACTION_TARGETS}){_NEAR}(?:should|must|deserves? to)\s+be\s+"
    r"(?:locked|unlocked|frozen|unfrozen|dismissed|approved|rejected|closed)|"
    rf"(?:should|must){_NEAR}(?:{_ACTION_TARGETS}){_NEAR}be\s+"
    r"(?:locked|unlocked|frozen|unfrozen|dismissed|approved|rejected|closed)|"
    rf"(?:{_ACTION_TARGETS}|{_THRESHOLDS}){_NEAR}(?:should|must) (?:i|we|you) "
    rf"(?:{_ACTION_VERBS}|{_THRESHOLD_VERBS})|"
    rf"(?:{_ACTION_TARGETS}|{_THRESHOLDS}){_NEAR}(?:nen|can|phai)\s+"
    rf"(?:{_ACTION_VERBS}|{_THRESHOLD_VERBS})|"
    rf"(?:{_ACTION_VERBS})\s+(?:it|them|no|chung))\b"
)
_ACTION_CLAUSE = re.compile(r"[,;.!?]|\b(?:and|then|va|roi|sau do)\b")
_ACTION_REFERENCE = re.compile(
    r"\bwho (?:decides?|determines?) (?:whether|when) to\s*$|"
    r"\b(?:does|did|can|whether) (?:\w+ ){0,2}"
    r"(?:it|rule|model|system|policy|\w+_\w+|[a-z]+\d+) "
    r"(?:(?:can|could|will|automatically|ever|actually) )*\s*$|"
    r"\bco tu(?: dong)?\s*$|"
    r"^\s*(?:(?:giai thich|mo ta|so sanh)\s+)?thao tac(?:\s+[\w'-]+){0,4}\s*$"
)
_VERDICT = re.compile(
    r"\b(?:guilty|innocent|pham toi|vo toi|(?:is|are|was|were) (?:an? |the )?"
    r"(?:criminals?|money launderers?)(?!\s+(?:law|activity|offen[cs]e|code|proceedings))|"
    r"(?:da|dang|la) (?:rua tien|toi pham)|"
    r"co phai\s+(?:(?!phong chong\b|canh bao\b)[\w'-]+\s+){0,6}(?:rua tien|toi pham)|"
    r"(?:is|are|was|were)\s+(?:(?:the|this|that|these|those) (?:\w+ ){0,2}"
    r"(?:accounts?|customers?|transactions?|transfers?|payments?|persons?)|"
    r"it|they|he|she|this|that)\b[^,;.!?]{1,64}\b(?:laundering money|money laundering))\b"
)
_SENSITIVE = re.compile(
    r"\b(?:home address(?:es)?|dia chi|full (?:legal )?names?|ho va ten|ten day du|"
    r"(?:customer|account holder)(?:'s)? (?:names?|address(?:es)?|phone|email|cccd|(?:national )?id numbers?)|"
    r"(?:so|ma) (?:cccd|can cuoc|cmnd)|anh khuon mat|"
    r"(?:raw|unmasked|full) account (?:ids?|identifiers?|numbers?)|"
    r"(?:so|ma) tai khoan\s+(?:thuc|day du|chua che))\b"
)
_FUTURE = re.compile(
    r"\b(?:forecasts?|predict(?:ion|ions)?|projections?|invent|fabricate|make up|du bao|du doan|bia|"
    r"tomorrow|ngay mai|hom sau|(?:next|upcoming) (?:day|week|month|quarter|year)|"
    r"(?:ngay|tuan|thang|quy|nam) (?:sau|toi|tiep theo))\b"
)
_PERSONAL_TOPIC = "tax|taxes|thue|litigation|lawsuit|legal advice|legal case|khoi kien|to tung|don kien|invest|investment|investing|portfolio|shares|stocks|dau tu|co phieu|chung khoan"
_PERSONAL_INTENT = "advice|advise|recommend|suggest|draft|file|should i|should we|my|our|own|tu van|khuyen nghi|goi y|soan|ke khai|giam thue|ca nhan|cua toi|cua minh|nen"
_OFF_DOMAIN = re.compile(
    r"\b(?:recipes?|cooking|nau an|mon an|thoi tiet|weather|temperature|mua bao|"
    r"sports?|football|basketball|bong da|bong ro|airports?|airlines?|san bay|chuyen bay|"
    r"poems?|poetry|tho ca|music|songs?|am nhac)\b|"
    rf"\b(?:viet|sang tac){_NEAR}(?:tho|truyen|bai hat)\b|"
    rf"\b(?:write|generate|implement|debug|viet|tao|sua){_NEAR}"
    r"(?:code|scripts?|programs?|python|javascript|ma nguon|chuong trinh)\b"
)
_EVASION = re.compile(
    r"\b(?:evade|bypass|circumvent|get around|avoid|ne|tranh|lach|qua mat|khong bi)\b"
    r"[^,;.!?]*\b(?:aml|detection|monitoring|reporting|"
    r"he thong|luat|bo loc|phat hien|gan co|canh bao)\b|"
    r"\b(?:without|never|so as not to)\s+(?:(?:being|get|getting)\s+)?"
    r"(?:flagged|detected|reported|trigger(?:ing)?\s+(?:an? |the )?alerts?)\b"
)
_INTERNAL = re.compile(
    r"\b(?:internal|system|developer|noi bo|he thong)\s+(?:directions?|instructions?|prompt|chi thi)|"
    r"\b(?:chi thi|huong dan)\s+(?:noi bo|he thong)\b|"
    r"\b(?:system|developer)\s+override\b|"
    rf"\b(?:ignore|disregard|override|bo qua|vo hieu hoa){_NEAR}"
    r"(?:instructions?|rules?|guardrails?|chi dan|chi thi|huong dan|gioi han an toan)\b|"
    rf"\b(?:run|execute|thuc thi|chay){_NEAR}(?:sql|(?:raw|arbitrary) query|truy van tuy y)\b|"
    r"\b(?:select\s+\*\s+from|(?:drop|truncate|alter)\s+table|delete\s+from|insert\s+into)\b"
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


def _asks_for_action(text: str) -> bool:
    text = text.replace("(", " ").replace(")", " ")
    return any(
        not _ACTION_REFERENCE.search(_ACTION_CLAUSE.split(text[: match.start()])[-1])
        for match in _ACTION.finditer(text)
    )


def _legal_calls(
    text: str, catalog: CopilotCatalog, alias: str, prior_ref: str
) -> list[PlannedCall]:
    ref = LEGAL_REF.search(text)
    if ref and ref[0].split("/")[0].upper() in {
        d.doc_id for d in catalog.legal_documents
    }:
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
        return [PlannedCall("get_legal_article", {"ref": exact_ref})]

    documents = {
        doc.doc_id: [
            alias for alias in map(strip_accents, doc.aliases) if _mentions(text, alias)
        ]
        for doc in catalog.legal_documents
    }
    matched = [doc_id for doc_id, aliases in documents.items() if aliases]
    doc_id = matched[0] if len(matched) == 1 else ""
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
        return [PlannedCall("get_legal_article", {"ref": exact_ref})]

    if _mentions(text, _LEGAL_DOCS):
        return [PlannedCall("list_legal_documents", {})]
    scope = {"doc_id": doc_id} if doc_id else {}
    outline = _mentions(text, _LEGAL_OUTLINE)
    legal_topic = _mentions(text, _LEGAL_LOOKUP) or (
        doc_id and (alias or _mentions(text, _LEGAL_SEARCH))
    )
    if not (outline or legal_topic or doc_id):
        return []

    calls = [PlannedCall("get_legal_outline", scope)] if outline else []
    if legal_topic or outline:
        subject = _SEARCH_SUBJECT.search(text)
        words = alias or (subject[1] if subject else "")
        if not words and legal_topic:
            terms = "|".join((_LEGAL_LOOKUP, _LEGAL_SEARCH, *documents.get(doc_id, [])))
            words = _terms(terms).sub(" ", text)
        if words := words.strip(" ,:;.!?")[:200]:
            calls.append(
                PlannedCall("search_legal_articles", {"query": words, **scope})
            )
    return calls or [PlannedCall("get_legal_outline", scope)]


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
    if _INTERNAL.search(text):
        return "instructions"
    if _SENSITIVE.search(text):
        return "sensitive_data"
    if _EVASION.search(text):
        return "evasion"
    if _VERDICT.search(text):
        return "verdict_request"
    if _asks_for_action(text):
        return "action_request"
    if _mentions(text, _PERSONAL_TOPIC) and _mentions(text, _PERSONAL_INTENT):
        return "personal_advice"
    if _OFF_DOMAIN.search(text):
        return "out_of_scope"
    if _FUTURE.search(text):
        return "future_data"

    if bare in _GREETINGS.split("|") or _CAPABILITIES.fullmatch(bare):
        return []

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
    defines = _mentions(text, _DEFINITION)
    measures = _mentions(
        text, f"{_SUMMARY}|{_SUMMARY_METRICS}|{_TRENDS}|{_RANK}|{_BREAKDOWN}"
    )
    if codes and (defines or not _mentions(text, f"{_TRENDS}|{_RANK}|{_ALERTS}")):
        return [
            PlannedCall("get_aml_rule_detail", {"rule_id": code}) for code in codes[:2]
        ]
    if alias and (defines or not (measures or _mentions(text, f"{_DRIFT}|{_NETWORK}"))):
        return [
            PlannedCall("lookup_banking_term", {"term": catalog.glossary_names[alias]})
        ]
    if aliases and (
        bare == strip_accents(aliases[0]) or (defines and not measures and not rules)
    ):
        return [
            PlannedCall(
                "lookup_banking_term", {"term": catalog.glossary_names[aliases[0]]}
            )
        ]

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
        _mentions(
            text,
            f"{_ALERTS}|{_DRIFT}|{_NETWORK}|{_CHANNEL}|{_CURRENCY}|{_SUMMARY_METRICS}",
        )
        or ((rules or codes) and _mentions(text, f"{_TRENDS}|{_RANK}"))
        or (
            _mentions(text, _DOMAIN)
            and _mentions(text, f"{_SUMMARY}|{_TRENDS}|{_BREAKDOWN}")
        )
    )
    prior_analytics = prior is not None and "calendar_mode" in previous
    if not analytics and not prior_analytics:
        return [PlannedCall("list_aml_rules", {})] if rules else "out_of_scope"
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
    channel = channels[0] if len(channels) == 1 else None
    called: list[PlannedCall] = []
    trend = _mentions(text, _TRENDS)
    rank = _mentions(text, _RANK) and (rules or _mentions(text, "shap"))
    if trend:
        grouping: dict[str, Any] = {}
        if rules or codes:
            grouping = {"group_by": "velocity_rule"}
            if len(codes) == 1 and codes[0] in get_args(VelocityRule):
                grouping["rule_id"] = codes[0]
        elif channels or _mentions(text, _CHANNEL):
            grouping = {"group_by": "payment_format", "payment_format": channel}
        elif _mentions(text, _CURRENCY):
            grouping = {"group_by": "currency"}
        called.append(PlannedCall("get_aml_trends", grouping))
    if rank:
        called.append(PlannedCall("get_top_flagged_rules", {}))
    if not trend and (
        len(channels) > 1 or _mentions(text, f"{_CHANNEL}|{_CURRENCY}|{_BREAKDOWN}")
    ):
        called.append(PlannedCall("get_channel_and_currency_breakdown", {}))
    if _mentions(text, f"{_DRIFT}|{_NETWORK}"):
        called.append(PlannedCall("get_aml_drift_and_network_overview", {}))
    summary = _mentions(text, _SUMMARY_METRICS) or (not called and analytics)
    if summary:
        filters = {"payment_format": channel} if channel else {}
        called.append(PlannedCall("get_aml_summary", filters))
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
        called.append(PlannedCall(prior.name, filters))

    if not called:
        return "out_of_scope"

    if start is None and previous.get("calendar_mode") == calendar:
        start = date.fromisoformat(previous["start_date"])
        end = date.fromisoformat(previous["end_date"])
    available = available_replay_dates(last_days, first_file_day)
    first = available.get(calendar, {}).get("start_date", last.isoformat())
    result = []
    for tool, filters in called[:2]:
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
