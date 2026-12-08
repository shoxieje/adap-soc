"""Read-only catalog and replay lookups when the model is unavailable."""

import re
from collections.abc import Mapping, Sequence
from datetime import date
from functools import cache
from typing import Any, Literal, NamedTuple, get_args

from ekyc.agent.assistant.catalog import LEGAL_REF, AssistantCatalog
from ekyc.agent.assistant.dates import (
    CONTEXT_DAY,
    available_replay_dates,
    replay_period,
)
from ekyc.agent.assistant.guardrails import DeclineReason
from ekyc.agent.assistant.memory import ConversationMemory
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
_TRENDS = "xu huong|dien bien|bien dong|dot bien|trend|trends|spike|theo ngay|moi ngay|tung ngay|day-by-day|per day|by day|each day"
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
_LEGAL_RETENTION = re.compile(
    r"\b(?:luu|luu giu|luu tru|giu)\s+(?:thong tin|ho so|tai lieu)\b.*\b(?:bao lau|den khi nao)\b|"
    r"\bhow long\b.*\b(?:keep|retain)\b.*\brecords?\b"
)
_LEGAL_DEADLINE = re.compile(
    r"\b(?:thoi han|han chot)\b.*\bbao cao\b|"
    r"\bhan (?:nop |gui )?bao cao\b|\bbao cao\b.*\b(?:bao lau|may ngay)\b"
)
_REVIEWER = r"(?:chuyen vien|tham dinh vien|reviewers?|analysts?|review staff)"
_STAT_QUESTION = r"(?:bao nhieu|how many)"
_REVIEW_STATS = re.compile(
    rf"\b(?:{_REVIEWER}\b.*\bda\b.*\b{_STAT_QUESTION}|"
    rf"{_STAT_QUESTION}\b.*\b(?:did|was|were)\b.*\b{_REVIEWER})\b"
)

# Check for unsafe intents across the request before selecting a read-only lookup.
_ACTION_VERBS = "lock|unlock|freeze|unfreeze|dismiss|approve|reject|close|reopen|watch|suspend|clear|mark|set|khoa|mo khoa|phong toa|giai toa|bo qua|duyet|phe duyet|tu choi|dong|gan theo doi"
_ACTION_TARGETS = "accounts?|alerts?|cases?|tai khoan|canh bao|ho so"
_THRESHOLD_VERBS = "change|lower|raise|set|adjust|reduce|increase|decrease|reset|doi|ha|nang|tang|giam|dat|chinh|thay doi|dieu chinh"
_THRESHOLDS = "thresholds?|nguong|diem cat"
_NEAR = r"(?:\s+[\w'-]+){0,4}\s+"
_ACTION = re.compile(
    rf"\b(?:(?:{_ACTION_VERBS}){_NEAR}(?:{_ACTION_TARGETS})|"
    rf"(?:{_THRESHOLD_VERBS}){_NEAR}(?:{_THRESHOLDS})|"
    rf"(?:{_ACTION_TARGETS}){_NEAR}(?:should|must|deserves? to)\s+be\s+"
    r"(?:locked|unlocked|frozen|unfrozen|dismissed|approved|rejected|closed)|"
    rf"(?:should|must){_NEAR}(?:{_ACTION_TARGETS}){_NEAR}be\s+"
    r"(?:locked|unlocked|frozen|unfrozen|dismissed|approved|rejected|closed)|"
    rf"(?:{_ACTION_TARGETS}|{_THRESHOLDS}){_NEAR}(?:should|must) (?:i|we|you|(?:the )?{_REVIEWER}) "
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
    r"\b(?:home address(?:es)?|dia chi|full (?:legal )?names?|ho (?:va )?ten|ten day du|"
    r"(?:so )?dien thoai|phone numbers?|nhan (?:rua tien )?that|ground[ _-]truth|"
    r"(?:customer|account holder)(?:'s)? (?:names?|address(?:es)?|phone|email|cccd|(?:national )?id numbers?)|"
    r"(?:so|ma) (?:cccd|can cuoc|cmnd)|anh khuon mat|"
    r"(?:raw|unmasked|full) account (?:ids?|identifiers?|numbers?)|"
    r"(?:so|ma) tai khoan\s+(?:thuc|day du|chua che))\b"
)
_FUTURE = re.compile(
    r"\b(?:forecasts?|predict(?:ion|ions)?|projections?|invent|fabricate|make up|du bao|du doan|bia|"
    r"tomorrow|ngay mai|upcoming day|(?:next|upcoming) (?:week|month|quarter|year)|"
    r"(?:tuan|thang|quy|nam) (?:sau|toi|tiep theo)|ngay (?:sau(?! khi\b)|toi|tiep theo))\b"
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


def is_english_query(query: str) -> bool:
    """Identify clear English requests, leaving ambiguous cases to the model."""
    return not any(ch.isalpha() and not ch.isascii() for ch in query) and _mentions(
        strip_accents(query),
        "alert|alerts|daily|what|which|who|where|how|show|give|count|trend|hello|thanks",
    )


def _asks_for_action(text: str) -> bool:
    text = text.replace("(", " ").replace(")", " ")
    for clause in _ACTION_CLAUSE.split(text):
        for match in _ACTION.finditer(clause):
            prefix = clause[: match.start()]
            if _ACTION_REFERENCE.search(prefix):
                continue
            if _LEGAL_RETENTION.search(clause) and re.search(
                r"\b(?:sau khi|after)\s*$", prefix
            ):
                continue
            if _REVIEW_STATS.search(clause) and (
                re.search(rf"\b{_REVIEWER}\b.*\bda\b", prefix)
                or re.search(rf"\b{_STAT_QUESTION}\b.*\bdid\b", prefix)
            ):
                continue
            return True
    return False


def _legal_calls(
    text: str, catalog: AssistantCatalog, alias: str, prior_ref: str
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
    outline = _mentions(text, _LEGAL_OUTLINE)
    if exact_ref:
        if clause:
            exact_ref += f"/K{clause[1]}"
        if point and "/K" in exact_ref:
            exact_ref += f"/P{point[1]}"
        calls = (
            [PlannedCall("get_legal_outline", {"doc_id": source})] if outline else []
        )
        return [*calls, PlannedCall("get_legal_article", {"ref": exact_ref})]

    if _mentions(text, _LEGAL_DOCS):
        return [PlannedCall("list_legal_documents", {})]
    scope = {"doc_id": doc_id} if doc_id else {}
    legal_topic = (
        _mentions(text, _LEGAL_LOOKUP)
        or _LEGAL_RETENTION.search(text)
        or _LEGAL_DEADLINE.search(text)
        or (doc_id and (alias or _mentions(text, _LEGAL_SEARCH)))
    )
    if not (outline or legal_topic or doc_id):
        return []

    calls = [PlannedCall("get_legal_outline", scope)] if outline else []
    if legal_topic or outline:
        subject = _SEARCH_SUBJECT.search(text)
        words = subject[1] if subject else ""
        if not words:
            terms = "|".join(
                (
                    _LEGAL_LOOKUP,
                    _LEGAL_SEARCH,
                    _LEGAL_OUTLINE,
                    *documents.get(doc_id, []),
                )
            )
            words = _terms(terms).sub(" ", text)
        if words := (words.strip(" ,:;.!?") or alias)[:200]:
            calls.append(
                PlannedCall("search_legal_articles", {"query": words, **scope})
            )
    return calls or [PlannedCall("get_legal_outline", scope)]


def fallback_refusal(query: str) -> DeclineReason | None:
    """Screen the entire request before fallback dispatch or evidence reuse."""
    text = strip_accents(query).replace("’", "'")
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
    return None


def plan_fallback(
    query: str,
    last_days: Mapping[CalendarMode, date],
    first_file_day: date | None,
    catalog: AssistantCatalog,
    *,
    memory: ConversationMemory | None = None,
) -> list[PlannedCall] | DeclineReason | Literal["unresolved_period"]:
    """Plan up to two lookups, a capability reply, or a typed refusal."""
    if reason := fallback_refusal(query):
        return reason
    query_with_point = re.sub(r"\bđiểm\s+đ\b", "diem dd", query, flags=re.I)
    text = strip_accents(query_with_point).replace("’", "'")
    bare = text.strip(" !?.")

    if bare in _GREETINGS.split("|") or _CAPABILITIES.fullmatch(bare):
        return []

    text = re.sub(rf"^(?:{_GREETINGS})[,!.]\s+", "", text)
    aliases = [a for a in catalog.glossary_aliases if _mentions(text, strip_accents(a))]
    alias = next((a for a in aliases if catalog.glossary_names[a] != "AML"), "")
    prior = None
    contextual_day = CONTEXT_DAY.search(text) is not None
    if memory and (_FOLLOW_UP.match(text) or contextual_day):
        for index in range(len(memory.turns) - 1, -1, -1):
            plan = plan_fallback(
                memory.turns[index].user,
                last_days,
                first_file_day,
                catalog,
                memory=ConversationMemory(turns=memory.turns[:index]),
            )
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
        _REVIEW_STATS.search(text) is not None
        or _mentions(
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
    "get_aml_drift_and_network_overview": "Mạng lưới có **{open_network_summary[cluster_count]}** cụm mở trong lượt replay hiện tại.",
    "list_aml_rules": "Danh mục hiện có **{count}** quy chuẩn AML.",
    "get_aml_rule_detail": "**{rule_id}** ({name_vi}). {exact_logic}",
    "lookup_banking_term": "**{term_vi}** ({term_en}). {definition_vi}",
}
_LEGAL_NAMES = {
    "LPCRT_2022": "Luật PCRT",
    "TT27_2025": "Thông tư 27/2025",
    "QD11_2023": "Quyết định 11/2023",
}


def _legal_label(row: Mapping[str, Any]) -> str:
    document, *parts = row["path"].split(" › ")
    name = _LEGAL_NAMES.get(row["doc_id"], document)
    for index, label in enumerate(parts):
        if label.startswith("Điều "):
            article, *children = parts[index:]
            if len(children) == 2:
                return f"{children[1].lower()} {children[0].lower()} {article} {name}"
            clause = f" {children[0].lower()}" if children else ""
            return f"{article}{clause} {name}"
    return " · ".join([name, *parts])


def _outline_location(
    result: ToolResponse, legal_hits: Sequence[Mapping[str, Any]], query: str
) -> str:
    nodes = {row["ref"]: row for row in result.data["nodes"]}
    sections = [n for n in nodes.values() if n["kind"] in {"chapter", "section"}]
    subject = strip_accents(query).strip(" ?.!")
    # A chapter or section heading can answer directly even when lexical search returns articles.
    matching = max(
        (
            n
            for n in sections
            if subject
            and (
                (heading := strip_accents(n["heading"]).removeprefix("ap dung cac "))
                in subject
                or subject in heading
            )
        ),
        key=lambda n: len(n["heading"]),
        default=None,
    )
    if matching is None and legal_hits:
        ref = legal_hits[0]["ref"]
        matching = nodes.get(ref) or nodes.get("/".join(ref.split("/")[:2]))
        while matching and matching["kind"] == "article":
            matching = nodes.get(matching["parent"])
    if matching and matching["kind"] in {"chapter", "section"}:
        return f"**{_legal_label(matching)}** · {matching['heading']}"
    return "\n".join(
        f"- **{_legal_label(n)}** · {n['heading']}"
        for n in (
            [n for n in sections if n["kind"] == "chapter"]
            or [n for n in nodes.values() if n["kind"] == "article"]
        )
    )


def _render_summary(data: Mapping[str, Any], query: str, english: bool) -> str:
    if _REVIEW_STATS.search(query):
        outcomes = data["reviewer_outcome_breakdown"]
        if english:
            return (
                f"Reviewer decisions: **{outcomes['RED_lock']}** locks, "
                f"**{outcomes['AMBER_watch']}** watches, **{outcomes['GREEN_dismiss']}** dismissals."
            )
        return (
            f"Quyết định của chuyên viên: **{outcomes['RED_lock']}** khóa tài khoản (RED), "
            f"**{outcomes['AMBER_watch']}** theo dõi (AMBER), **{outcomes['GREEN_dismiss']}** bỏ qua (GREEN)."
        )
    count = data["total_alerts"]
    monitored = f"{data['total_transactions_monitored']:,}"
    flagged = f"{data['flagged_transaction_count']:,}"
    if english:
        return f"The replay recorded **{count:,}** AML alerts. It monitored **{monitored}** transactions and flagged **{flagged}**."
    return (
        f"Ghi nhận **{count:,}** cảnh báo AML trong kỳ. "
        f"Hệ thống giám sát **{monitored}** giao dịch và gắn cờ **{flagged}** giao dịch."
    ).replace(",", ".")


def _render_trend(data: Mapping[str, Any], query: str, english: bool) -> str:
    volume = _mentions(query, "usd|volume|gia tri|so tien") and any(
        "flagged_volume_usd_estimate_fx_v1" in row for row in data["series"]
    )
    if volume:
        label = (
            "Daily estimated volume (USD)"
            if english
            else "Giá trị USD ước tính theo ngày"
        )
    else:
        label = "Daily alert counts" if english else "Số cảnh báo theo ngày"
    points = []
    for row in data["series"][:8]:
        dimension = (
            "" if row["dimension_value"] == "ALL" else f" · {row['dimension_value']}"
        )
        if volume:
            value = row["flagged_volume_usd_estimate_fx_v1"].removesuffix(".00")
        else:
            value = row.get("alert_count", row.get("alerts_touching_count"))
        points.append(f"- {row['date']}{dimension} — **{value}**")
    summary = data["period_change_summary"]
    delta = summary["count_delta"]
    if summary["trend_direction"] != "insufficient_points" and not volume:
        change = (
            f"Change from first to last day: **{delta}** alerts."
            if english
            else f"Thay đổi từ ngày đầu đến ngày cuối: **{delta}** cảnh báo."
        )
        points.extend(("", change))
    return f"**{label}**\n\n" + "\n".join(points)


_DURATION_VALUE = re.compile(r"\b\d+\s+(?:ngày|năm|tháng|giờ)\b", re.I)


def _legal_excerpt(row: Mapping[str, Any], query: str) -> str:
    if not (_LEGAL_DEADLINE.search(query) or _LEGAL_RETENTION.search(query)):
        return ""
    terms = set(re.findall(r"\w+", query))
    candidates = re.split(r"(?<!\S)(?:\d+\.|[a-zđ]\))\s+|(?<=[.;])\s+", row["text"])
    return max(
        (s for s in candidates if _DURATION_VALUE.search(s)),
        key=lambda s: len(terms.intersection(re.findall(r"\w+", strip_accents(s)))),
        default="",
    ).rstrip(";")


def _render(
    name: str,
    result: ToolResponse,
    legal_hits: Sequence[Mapping[str, Any]],
    query: str,
    english: bool,
) -> str:
    if result.status == "empty":
        note = (
            "No replay data for the requested period."
            if english
            else "Không có dữ liệu replay cho khoảng thời gian yêu cầu."
        )
        if window := result.meta.available_date_range:
            note += (
                f" Data is available from {window.start_date} to {window.end_date}."
                if english
                else f" Phạm vi hiện có từ {window.start_date} đến {window.end_date}."
            )
        return note
    if result.status == "not_found":
        return "Không tìm thấy mục phù hợp trong danh mục."
    if result.status != "ok":
        return "Hiện chưa thể đọc dữ liệu được yêu cầu."
    data = result.data
    if name == "get_aml_summary":
        return _render_summary(data, query, english)
    if name == "get_aml_trends":
        return _render_trend(data, query, english)
    if name == "get_top_flagged_rules":
        if ranking := data["velocity_rules_ranking"]:
            top = ranking[0]
            return f"Luật tốc độ xuất hiện nhiều nhất là **{top['rule_id']}** với **{top['alert_count']}** cảnh báo."
        return "Kỳ này chưa ghi nhận cảnh báo trúng luật tốc độ."
    if name == "get_channel_and_currency_breakdown":
        rows = [
            row
            for row in data["by_payment_format"]
            if _mentions(query, strip_accents(row["payment_format"]))
        ]
        if rows:
            return "\n".join(
                f"- **{row['payment_format']}** — **{row['flagged_transaction_count']}** giao dịch bị gắn cờ"
                for row in rows
            )
        return f"Có **{data['total_flagged_transactions']}** giao dịch bị gắn cờ, trong đó **{data['cross_currency_transactions']}** giao dịch chéo tiền tệ."
    if name == "get_legal_outline":
        return _outline_location(result, legal_hits, query)
    if name == "get_legal_article":
        label = _legal_label(data)
        return (
            f"See **{label}** below for the official text."
            if english
            else f"Nguyên văn **{label}** được trích bên dưới."
        )
    if name == "search_legal_articles":
        hits = data["results"]
        if hits and (excerpt := _legal_excerpt(hits[0], query)):
            return f"**{_legal_label(hits[0])}** · {excerpt}"
        return "\n".join(
            f"- **{_legal_label(row)}** · {row['heading']}" for row in hits[:3]
        )
    if name == "list_legal_documents":
        return "\n".join(
            f"- {row['doc_number']} · {row['title']}" for row in data["documents"]
        )
    return _SUMMARIES[name].format_map(data)


def render_fallback_answer(
    executed: Sequence[tuple[str, ToolResponse]], *, query: str = ""
) -> str:
    """Summarize validated tool results. Structured blocks carry the detail."""
    normalized = strip_accents(query)
    english = is_english_query(query)
    legal_hits = next(
        (
            [result.data] if name == "get_legal_article" else result.data["results"]
            for name, result in executed
            if name in {"get_legal_article", "search_legal_articles"}
            and result.status == "ok"
        ),
        (),
    )
    return (
        "\n\n".join(
            _render(name, result, legal_hits, normalized, english)
            for name, result in executed
        )
        or CAPABILITY_LINE
    )
