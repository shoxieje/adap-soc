"""Optional LLM rewording of the investigator's template note.

The template note is the evidence. The LLM may only say it again in easier Vietnamese, and its
wording is used only when it adds, drops or changes nothing the checks below can see; otherwise
the template stands and the reason is logged. The LLM gets typed data and no tool: it cannot
call a tool, write or lock anything.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from json import loads
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic_core import to_json

from ekyc.agent.guardrails.numbers import NUMBER_RE, Call, numbers_come_from_tools
from ekyc.agent.guardrails.wording import CURRENCY_NAMES, fold, has_banned_word
from ekyc.agent.llm import LLMClient, LLMInvalidOutput, LLMUnavailable

PROMPT_ID = "investigator_system/v1"

_CURRENCY = re.compile(
    r"(?<!\w)(?:"
    + "|".join(re.escape(n) for n in sorted(CURRENCY_NAMES, key=len, reverse=True))
    + r"|[A-Z]{3})(?!\w)"
)
_AMOUNT = re.compile(rf"({NUMBER_RE.pattern})\s+({_CURRENCY.pattern})")
_ACCOUNT = re.compile(r"\b[\w.-]+/[\w.-]+\b")
_NEGATION = re.compile(r"(?<!\w)(?:không|chưa|chẳng|chả|not|no|none|without)(?!\w)")
_DIRECTION = re.compile(r"(?<!\w)(?:tăng|giảm|increase[sd]?|decrease[sd]?)(?!\w)")
_LONGEST = 1.5  # a rewording longer than this many times the template adds something


class Wording(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4000)


def _reasons(calls: Sequence[Call]) -> list[Any]:
    return [
        item
        for call in calls
        if call.name == "reasons" and isinstance(call.result, list)
        for item in call.result
    ]


def _evidence(template: str, calls: Sequence[Call]) -> str:
    """The template without what each reason measures. That sentence explains a reason (it
    may name a currency, the payment format or how many terms were merged); the rest is the
    evidence a wording must keep."""
    for item in _reasons(calls):
        template = template.replace(unicodedata.normalize("NFC", item.text), "")
    return template


def _missing_or_new(candidate: list[str], template: list[str], kept: list[str]) -> bool:
    """`candidate` adds or changes one of `template`'s, or drops one of `kept`'s."""
    got = Counter(candidate)
    return bool(got - Counter(template)) or bool(Counter(kept) - got)


def problem(candidate: str, template: str, calls: Sequence[Call]) -> str:
    """The first reason `candidate` is not a faithful rewording of `template`; "" if it is.
    It keeps every number and currency of the evidence and adds none; it may shorten what
    each reason measures."""
    candidate = unicodedata.normalize("NFC", candidate)
    template = unicodedata.normalize("NFC", template)
    evidence = _evidence(template, calls)
    low, base = fold(candidate), fold(template)
    if not candidate.strip():
        return "empty"
    if _missing_or_new(
        NUMBER_RE.findall(candidate),
        NUMBER_RE.findall(template),
        NUMBER_RE.findall(evidence),
    ):
        return "number"
    if not numbers_come_from_tools(candidate, calls):
        return "number_not_from_tools"
    if _missing_or_new(
        _CURRENCY.findall(candidate),
        _CURRENCY.findall(template),
        _CURRENCY.findall(evidence),
    ):
        return "currency"
    if Counter(_AMOUNT.findall(candidate)) != Counter(_AMOUNT.findall(template)):
        return "currency"  # an amount moved to another currency
    if set(_ACCOUNT.findall(candidate)) != set(_ACCOUNT.findall(template)):
        return "account"
    if has_banned_word(candidate):
        return "banned_word"
    # exact: the evidence's negations ("không có dữ liệu" must stay so) and those of any
    # explanation kept word for word, nothing added
    kept = [fold(item.text) for item in _reasons(calls) if fold(item.text) in low]
    if Counter(_NEGATION.findall(low)) != Counter(
        _NEGATION.findall(" ".join([fold(evidence), *kept]))
    ):
        return "negation"
    if set(_DIRECTION.findall(low)) != set(_DIRECTION.findall(base)):
        return "direction"  # a reason that raised the score now lowers it
    if not all(fold(item.label) in low for item in _reasons(calls)):
        return "reason"
    if len(candidate) > _LONGEST * len(template):
        return "too_long"
    return ""


def reword(
    llm: LLMClient, template: str, calls: Sequence[Call]
) -> tuple[str | None, str]:
    """(the LLM's wording, "") when it passes every check, else (None, why not)."""
    data = {
        "template_note": template,
        "tool_results": [
            {"tool": call.name, "result": loads(to_json(call.result))} for call in calls
        ],
    }
    try:
        answer = llm.structured(prompt_id=PROMPT_ID, data=data, schema=Wording)
    except LLMInvalidOutput, ValidationError:
        return None, "llm_invalid_output"
    except LLMUnavailable:
        return None, "llm_unavailable"
    text = answer.text.strip()
    why = problem(text, template, calls)
    return (None, why) if why else (text, "")
