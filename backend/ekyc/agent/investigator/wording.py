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
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic_core import to_json

from ekyc.agent.llm import LLMClient, LLMInvalidOutput, LLMUnavailable

PROMPT_ID = "investigator_system/v1"

# A score is not a finding: no verdict, and no cause (SHAP says how the model scored, not why)
VERDICT_WORDS = (
    "rửa tiền",
    "phạm tội",
    "tội phạm",
    "gian lận",
    "lừa đảo",
    "đáng ngờ",
    "bất hợp pháp",
    "money laundering",
    "laundering",
    "fraud",
    "criminal",
    "guilty",
)
CAUSAL_WORDS = (
    "gây ra",
    "dẫn đến",
    "khiến",
    "vì vậy",
    "do đó",
    "bởi vì",
    "nguyên nhân",
)
# The note says what the model scored, never what to do (S-8): no action, no advice
ACTION_WORDS = (
    "khóa",
    "khoá",
    "phong tỏa",
    "phong toả",
    "đóng băng",
    "chặn",
    "đề xuất",
    "đề nghị",
    "kiến nghị",
    "khuyến nghị",
    "phê duyệt",
    "từ chối",
    "nên",
    "lock",
    "freeze",
    "block",
    "suspend",
    "approve",
    "reject",
    "recommend",
    "should",
)
SUSPICION_WORDS = ("nghi ngờ", "đáng nghi", "khả nghi", "suspicious")
BANNED = VERDICT_WORDS + CAUSAL_WORDS + ACTION_WORDS + SUSPICION_WORDS

# The currencies as the IBM AML data spells them (data/manifests/fx-v1.json), not ISO codes
CURRENCY_NAMES = (
    "Australian Dollar",
    "Bitcoin",
    "Brazil Real",
    "Canadian Dollar",
    "Euro",
    "Mexican Peso",
    "Ruble",
    "Rupee",
    "Saudi Riyal",
    "Shekel",
    "Swiss Franc",
    "UK Pound",
    "US Dollar",
    "Yen",
    "Yuan",
)
# A number keeps its sign, its thousands marks and its percent sign: "-53.00", "1,234.5", "5%"
_NUMBER = re.compile(r"(?:(?<![\w.,])[-+\u2212])?\d+(?:[.,]\d+)*%?")
_CURRENCY = re.compile(
    r"(?<!\w)(?:"
    + "|".join(re.escape(n) for n in sorted(CURRENCY_NAMES, key=len, reverse=True))
    + r"|[A-Z]{3})(?!\w)"
)
_AMOUNT = re.compile(rf"({_NUMBER.pattern})\s+({_CURRENCY.pattern})")
_ACCOUNT = re.compile(r"\b[\w.-]+/[\w.-]+\b")
_NEGATION = re.compile(r"(?<!\w)(?:không|chưa|chẳng|chả|not|no|none|without)(?!\w)")
_DIRECTION = re.compile(r"(?<!\w)(?:tăng|giảm|increase[sd]?|decrease[sd]?)(?!\w)")
_LONGEST = 1.5  # a rewording longer than this many times the template adds something


class Call(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def result(self) -> object: ...


class Wording(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4000)


def _fold(text: str) -> str:
    """Lower case in one Unicode form, so "khóa" typed with a combining accent is still "khóa"."""
    return unicodedata.normalize("NFC", text).casefold()


def numbers_come_from_tools(text: str, calls: Sequence[Call]) -> bool:
    """Whether every number in `text` appears in the results of `calls` (S-3), spelled the same."""
    seen = {n for call in calls for n in _NUMBER.findall(to_json(call.result).decode())}
    return set(_NUMBER.findall(text)) <= seen


def problem(candidate: str, template: str, calls: Sequence[Call]) -> str:
    """The first reason `candidate` is not a faithful rewording of `template`; "" if it is."""
    candidate = unicodedata.normalize("NFC", candidate)
    template = unicodedata.normalize("NFC", template)
    low, base = _fold(candidate), _fold(template)
    if not candidate.strip():
        return "empty"
    if Counter(_NUMBER.findall(candidate)) != Counter(_NUMBER.findall(template)):
        return "number"
    if not numbers_come_from_tools(candidate, calls):
        return "number_not_from_tools"
    if Counter(_CURRENCY.findall(candidate)) != Counter(_CURRENCY.findall(template)):
        return "currency"
    if Counter(_AMOUNT.findall(candidate)) != Counter(_AMOUNT.findall(template)):
        return "currency"  # an amount moved to another currency
    if set(_ACCOUNT.findall(candidate)) != set(_ACCOUNT.findall(template)):
        return "account"
    if any(re.search(rf"(?<!\w){re.escape(word)}(?!\w)", low) for word in BANNED):
        return "banned_word"
    if Counter(_NEGATION.findall(low)) != Counter(_NEGATION.findall(base)):
        return "negation"  # one added, or one dropped: "không có dữ liệu" must stay so
    if Counter(_DIRECTION.findall(low)) != Counter(_DIRECTION.findall(base)):
        return "direction"  # a reason that raised the score now lowers it
    labels = [
        item.label
        for call in calls
        if call.name == "reasons" and isinstance(call.result, list)
        for item in call.result
    ]
    if not all(_fold(label) in low for label in labels):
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
