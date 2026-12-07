"""Generate a short summary of the typed investigator evidence and check its claims."""

import re
import unicodedata
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, ValidationError

from ekyc.agent.guardrails.numbers import NUMBER_RE, Call, numbers_come_from_tools
from ekyc.agent.guardrails.pii import contains_pii_value
from ekyc.agent.guardrails.wording import CURRENCY_NAMES, has_banned_word, strip_accents
from ekyc.agent.llm import LLMClient, LLMInvalidOutput, LLMUnavailable
from ekyc.contracts.alert import (
    SUMMARY_MAX_LENGTH,
    InvestigationFacts,
    InvestigationReason,
)

PROMPT_ID = "investigator_system/v2"

_ACCOUNT = re.compile(r"(?<![\w/])[\w.-]+/\w+(?:[.-]\w+)*(?![\w/])")
_ACCOUNT_NUMBER = re.compile(
    r"\b(?:tài khoản|account)\s+(?:số\s+)?[#:]?\s*\w*\d\w*\b",
    re.IGNORECASE,
)
_CURRENCY_ALIASES = (
    "dollar",
    "pound",
    "peso",
    "franc",
    "won",
    "baht",
    "ringgit",
    "dinar",
    "dirham",
    "đô la",
    "đô",
    "bảng anh",
    "nhân dân tệ",
    "đồng việt nam",
)
_CURRENCY_CODES = (
    "USD",
    "EUR",
    "GBP",
    "AUD",
    "BRL",
    "CAD",
    "MXN",
    "RUB",
    "INR",
    "SAR",
    "ILS",
    "CHF",
    "JPY",
    "CNY",
    "BTC",
    "VND",
    "KRW",
    "THB",
    "MYR",
    "SGD",
    "HKD",
)
_CURRENCY_SYMBOL = re.compile(r"[$€£¥₫₹₿₽₪]")
_NEGATION = re.compile(
    r"\b(?:khong|chua|chang|cha|thieu|vang mat|not|no|none|without|never|"
    r"neither|cannot|can.t|lack|absent)\b"
)
_INCREASE = re.compile(r"\b(?:tang|nang|day len|cao hon|increase\w*|rais\w*|higher)\b")
_DECREASE = re.compile(r"\b(?:giam|ha|keo xuong|thap hon|decrease\w*|reduc\w*|lower)\b")
_SENTENCE = re.compile(r"[!?]+|\.(?!\d)")
_CLAUSE = re.compile(r"[;:]|,(?!\d)|\b(?:trong khi|nhung|whereas|but)\b")
_SCALED_NUMBER = re.compile(
    rf"{NUMBER_RE.pattern}(?:[eE][+-]?\d|\s*(?:[kmb]|nghin|ngan|trieu|ty|"
    r"phan tram|percent|thousand|million|billion)\b|\s+%)"
)


class Wording(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str  # checked below so an overlong response has its own fallback reason


def _mentions(label: str, text: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(label)}(?!\w)", text))


def _directions_agree(clause: str, reasons: Sequence[InvestigationReason]) -> bool:
    """A clause's direction matches the reasons it names; one that names none is true only
    when every reason with a direction moved the score that way."""
    named = {r.direction for r in reasons if _mentions(strip_accents(r.label), clause)}
    directions = {
        direction
        for direction, pattern in (("increase", _INCREASE), ("decrease", _DECREASE))
        if pattern.search(clause)
    }
    if not directions:
        return True
    if len(directions) > 1:
        return False
    return directions == (named or {r.direction for r in reasons if r.direction})


def _problem(
    text: str,
    facts: InvestigationFacts,
    reasons: Sequence[InvestigationReason],
    calls: Sequence[Call],
) -> str:
    if not text:
        return "empty"
    if len(text) > SUMMARY_MAX_LENGTH:
        return "too_long"
    if any(unicodedata.category(char).startswith("C") for char in text):
        return "format"

    accounts = {facts.account_id, *facts.related_accounts}
    if set(_ACCOUNT.findall(text)) - accounts:
        return "account"
    prose = _ACCOUNT.sub(" ", text)
    if _ACCOUNT_NUMBER.search(prose):
        return "account"
    if contains_pii_value(prose):
        return "pii"
    if has_banned_word(" ".join(prose.split())):
        return "banned_word"

    totals = [*facts.sent_totals, *facts.received_totals]
    currencies = {item.currency for item in totals}
    currency_words = currencies.union(
        CURRENCY_NAMES, _CURRENCY_ALIASES, _CURRENCY_CODES
    )
    currency_pattern = re.compile(
        r"(?<!\w)(?i:"
        + "|".join(
            re.escape(word)
            for word in sorted(currency_words, key=lambda word: (-len(word), word))
        )
        + r")s?(?!\w)|(?<!\w)[A-Z]{3}(?!\w)"
    )
    # capitals the reasons themselves use (the payment format "ACH") are not currency codes
    named_by_reasons = set(
        re.findall(
            r"(?<!\w)[A-Z]{3}(?!\w)",
            " ".join(f"{r.label} {r.value or ''} {r.description}" for r in reasons),
        )
    ) - set(_CURRENCY_CODES)
    mentions = [
        match
        for match in currency_pattern.finditer(prose)
        if match[0] not in named_by_reasons
    ]
    if _CURRENCY_SYMBOL.search(prose) or {match[0] for match in mentions} - currencies:
        return "currency"

    values = {
        str(facts.sent_count),
        str(facts.received_count),
        str(facts.counterparty_count),
        *(str(item.amount) for item in totals),
        *(
            n
            for reason in reasons
            for n in NUMBER_RE.findall(
                f"{reason.label} {reason.value or ''} {reason.description} {reason.merged}"
            )
        ),
    }
    if facts.related_total_paths is not None:
        values.add(str(facts.related_total_paths))
    if set(NUMBER_RE.findall(prose)) - values or _SCALED_NUMBER.search(
        strip_accents(prose)
    ):
        return "number"
    if not numbers_come_from_tools(text, calls):
        return "number_not_from_tools"
    amounts = {(str(item.amount), item.currency) for item in totals}
    for match in mentions:
        before = re.search(rf"({NUMBER_RE.pattern})\s*$", prose[: match.start()])
        after = NUMBER_RE.match(prose[match.end() :].lstrip())
        if (before and (before[1], match[0]) not in amounts) or (
            after and (after[0], match[0]) not in amounts
        ):
            return "currency"

    sentences = [
        sentence.strip()
        for sentence in _SENTENCE.split(strip_accents(prose))
        if sentence.strip()
    ]
    if len(sentences) > 2:
        return "format"
    supported_negations = {
        phrase
        for available, phrase in (
            (facts.sent_count == 0, "khong co giao dich gui"),
            (facts.received_count == 0, "khong co giao dich nhan"),
            (not facts.related_accounts, "khong co tai khoan lien quan"),
        )
        if available
    }
    if any(
        _NEGATION.search(sentence) and sentence not in supported_negations
        for sentence in sentences
    ):
        return "negation"
    if any(
        not _directions_agree(clause, reasons)
        for sentence in sentences
        for clause in _CLAUSE.split(sentence)
    ):
        return "direction"
    return ""


def summarize(
    llm: LLMClient,
    facts: InvestigationFacts,
    reasons: Sequence[InvestigationReason],
    calls: Sequence[Call],
) -> tuple[str | None, str]:
    data = {
        "facts": facts.model_dump(mode="json"),
        "reasons": [reason.model_dump(mode="json") for reason in reasons],
    }
    try:
        answer = llm.structured(prompt_id=PROMPT_ID, data=data, schema=Wording)
    except LLMInvalidOutput, ValidationError:
        return None, "llm_invalid_output"
    except LLMUnavailable:
        return None, "llm_unavailable"
    text = unicodedata.normalize("NFC", answer.text).strip()
    why = _problem(text, facts, reasons, calls)
    return (None, why) if why else (text, "")
