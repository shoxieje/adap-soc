"""Shared number matching and number-provenance checks for onboarding, investigator, and copilot.

- `number_matches`: exact single-quote match against a known numeric field (onboarding explainer,
  copilot evidence facts). Rejects ambiguous single-separator grouping (`1,200`, `1.000`).
- `numbers_come_from_tools`: strict spelling provenance used by the alert investigator (S-3).
- `ungrounded_numbers`: prose provenance against JSON-able tool results for the reviewer copilot.
  Accepts Vietnamese and English grouping (`1.234.567` / `1,234,567`), decimal `,` or `.`, `%`
  and ratio forms, tool-style rounding, and ignores non-fact numbers (dates, rule/decision codes,
  legal article/clause references, and list ordinals).
"""

import math
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation
from json import loads
from typing import Protocol

from pydantic_core import to_json

# ---- exact single-quote matching -------------------------------------------------------

_PLAIN = re.compile(r"[+-]?[0-9]+(?:[.,][0-9]+)?")
_GROUPED = (
    (r"[+-]?[0-9]{1,3}(?: [0-9]{3})+(?:[.,][0-9]+)?", " ", ","),
    (r"[+-]?[0-9]{1,3}(?:,[0-9]{3})+\.[0-9]+", ",", "."),
    (r"[+-]?[0-9]{1,3}(?:\.[0-9]{3})+,[0-9]+", ".", ","),
    (r"[+-]?[0-9]{1,3}(?:,[0-9]{3}){2,}", ",", "."),
    (r"[+-]?[0-9]{1,3}(?:\.[0-9]{3}){2,}", ".", ","),
)


def number_matches(quote: str, expected: float | Decimal, *, ratio: bool) -> bool:
    value = " ".join(quote.split())
    percentage = value.endswith("%")
    if percentage:
        if not ratio or not 0 <= expected <= 1:
            return False
        value = value[:-1].strip()

    if _PLAIN.fullmatch(value):
        normalized = value.replace(",", ".")
    else:
        for pattern, grouping, decimal in _GROUPED:
            if re.fullmatch(pattern, value):
                normalized = value.replace(grouping, "").replace(decimal, ".")
                break
        else:
            return False

    number = Decimal(normalized)
    if percentage:
        sign, digits, exponent = number.as_tuple()
        assert isinstance(exponent, int)
        number = Decimal((sign, digits, exponent - 2))
    return number == Decimal(str(expected))


# ---- strict investigator tool-number provenance (S-3) ----------------------------------

# A number keeps its sign, its thousands marks and its percent sign: "-53.00", "1,234.5", "5%"
NUMBER_RE = re.compile(r"(?:(?<![\w.,])[-+\u2212])?\d+(?:[.,]\d+)*%?")


class Call(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def result(self) -> object: ...


def numbers_come_from_tools(text: str, calls: Sequence[Call]) -> bool:
    """Whether every number in `text` appears in the results of `calls` (S-3), spelled the same."""
    seen = {
        n for call in calls for n in NUMBER_RE.findall(to_json(call.result).decode())
    }
    return set(NUMBER_RE.findall(text)) <= seen


# ---- prose number provenance for model-driven answers ----------------------------------

_DECIMAL_STR = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")
_MASKED_ID_RE = re.compile(r"•+[0-9A-Za-z]+")
_EMBEDDED_TOOL_NUMBER = re.compile(
    r"(?<![A-Za-z0-9_])[-+\u2212]?\d+(?:[.,]\d+)?%?(?![A-Za-z0-9_])"
)

_CLOCK_TIME = (
    r"(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:[.,]\d+)?)?"
    r"(?:[Zz]|[+-]\d{2}:?\d{2})?"
)
_DATE_TIME_PATTERNS = (
    re.compile(
        rf"\b\d{{4}}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?:[Tt ]{_CLOCK_TIME})?\b"
    ),
    re.compile(rf"\b{_CLOCK_TIME}\b"),
    # Vietnamese slash dates: 30/11/2026, 08/09/2022
    re.compile(r"\b(?:0?[1-9]|[12]\d|3[01])/(?:0?[1-9]|1[0-2])/(?:19|20)\d{2}\b"),
)

# Non-fact spans stripped before scanning prose for factual numbers.
_NON_FACT_PATTERNS: tuple[re.Pattern[str], ...] = (
    *_DATE_TIME_PATTERNS,
    # Vietnamese legal document numbers: 14/2022/QH15, 27/2025/TT-NHNN, 11/2023/QĐ-TTg
    re.compile(r"\b\d{1,4}/\d{4}/[A-Za-zĐđ0-9-]+\b"),
    # Hyphenated rule/decision/model codes: D-008, D-049, AML-1, aml-1/r02, S-13
    re.compile(r"\b[A-Za-zĐđ]{1,6}-\d+(?:[./-][A-Za-z0-9]+)*\b"),
    # Legal articles, clauses, documents and Vietnamese ordinals/steps
    re.compile(
        r"(?<!\w)(?:điều|khoản|mục|chương|phụ lục|phần|bước|thứ|"
        r"luật(?:\s+số)?|thông tư(?:\s+số)?|nghị định(?:\s+số)?|quyết định(?:\s+số)?)\s+"
        r"\d+(?:\.\d+)*[a-z]?(?!\w)",
        flags=re.IGNORECASE,
    ),
    # English legal refs and steps: Article 9, Art. 28a, Clause 2, Section 4, Step 2
    re.compile(
        r"(?<!\w)(?:article|art\.?|clause|section|sec\.?|paragraph|para\.?|"
        r"part|chapter|appendix|circular|decree|decision|law|recommendation|step)\s+"
        r"\d+(?:\.\d+)*[a-z]?(?!\w)",
        flags=re.IGNORECASE,
    ),
    # English ordinals: 1st, 2nd, 3rd, 4th
    re.compile(r"\b\d+(?:st|nd|rd|th)\b", flags=re.IGNORECASE),
    # Line-start numbered list or heading markers: "1. ", "2) ", "> 3. ", "### 1. "
    re.compile(r"(?m)^[ \t]*(?:(?:#{1,6}|>)[ \t]*)?\d{1,2}[.)](?=\s)"),
)

_SCALE_WORDS: dict[str, Decimal] = {
    "k": Decimal("1000"),
    "m": Decimal("1000000"),
    "b": Decimal("1000000000"),
    "nghìn": Decimal("1000"),
    "ngàn": Decimal("1000"),
    "triệu": Decimal("1000000"),
    "tỷ": Decimal("1000000000"),
    "thousand": Decimal("1000"),
    "million": Decimal("1000000"),
    "billion": Decimal("1000000000"),
}

_PROSE_TOKEN = re.compile(
    r"(?<!\w)"
    r"(?P<sign>(?<![\w%])[-+\u2212])?"
    r"(?P<body>"
    r"\d+(?:[.,]\d+)?[eE][+-]?\d+|"
    r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?|"
    r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?|"
    r"[1-9]\d{0,2}(?: \d{3})+(?:[.,]\d+)?|"
    r"\d+(?:[.,]\d+)?"
    r")"
    r"(?:"
    r"(?P<pct>\s*%|\s+(?:phần trăm|percent)(?!\w))|"
    r"(?P<short_scale>[kKmMbB](?!\w))|"
    r"\s+(?P<word_scale>nghìn|ngàn|triệu|tỷ(?!\s+(?:giá|lệ|trọng))|thousand|million|billion)(?!\w)"
    r")?",
    flags=re.IGNORECASE,
)

_SINGLE_GROUPED_RE = re.compile(r"^[1-9]\d{0,2}[.,]\d{3}$")


@dataclass(frozen=True)
class _GroundedNumber:
    value: Decimal
    is_pct: bool


def _is_pct_field(field: str) -> bool:
    low = field.lower()
    return low.endswith("_pct") or "percent" in low or low == "pct"


def _collect_tool_evidence(
    value: object,
    field: str,
    numbers: list[_GroundedNumber],
    masked_ids: set[str],
) -> None:
    if isinstance(value, Mapping):
        if (
            "tool_name" in value
            and "result" in value
            and isinstance(value.get("result"), Mapping)
        ):
            _collect_tool_evidence(value["result"], "", numbers, masked_ids)
            return
        if (
            "status" in value
            and "data" in value
            and isinstance(value.get("status"), str)
        ):
            if value["status"] == "ok":
                _collect_tool_evidence(value["data"], "", numbers, masked_ids)
            return
        for key, item in value.items():
            _collect_tool_evidence(item, str(key), numbers, masked_ids)
        return

    if isinstance(value, list):
        for item in value:
            _collect_tool_evidence(item, field, numbers, masked_ids)
        return

    if value is None or isinstance(value, bool):
        return

    if isinstance(value, int | float):
        if isinstance(value, float) and not math.isfinite(value):
            return
        try:
            numbers.append(_GroundedNumber(Decimal(str(value)), _is_pct_field(field)))
        except InvalidOperation:
            return
        return

    if isinstance(value, str):
        stripped = value.strip()
        if _DECIMAL_STR.fullmatch(stripped):
            try:
                numbers.append(_GroundedNumber(Decimal(stripped), _is_pct_field(field)))
            except InvalidOperation:
                pass
            return
        for masked in _MASKED_ID_RE.findall(value):
            masked_ids.add(masked)
        for pattern in _DATE_TIME_PATTERNS:
            value = pattern.sub(" ", value)
        for token in _EMBEDDED_TOOL_NUMBER.findall(value):
            pct = token.endswith("%")
            raw = token[:-1] if pct else token
            raw = raw.replace("\u2212", "-").replace(",", ".")
            try:
                numbers.append(_GroundedNumber(Decimal(raw), pct))
            except InvalidOperation:
                continue


def _decimals_of(value: Decimal) -> int:
    exp = value.as_tuple().exponent
    assert isinstance(exp, int)
    return max(0, -exp)


def _parse_body(body: str, sign: str) -> list[tuple[Decimal, int]]:
    """Parse a prose number body into `(value, decimal_places)` candidates (`-1` = exact only)."""
    prefix = "-" if sign in {"-", "\u2212"} else ""
    if "e" in body or "E" in body:
        try:
            return [(Decimal(prefix + body.replace(",", ".")), -1)]
        except InvalidOperation:
            return []

    if " " in body:
        normalized = body.replace(" ", "").replace(",", ".")
        val = Decimal(prefix + normalized)
        return [(val, _decimals_of(val))]

    if "," in body and "." in body:
        if body.rfind(",") > body.rfind("."):
            normalized = body.replace(".", "").replace(",", ".")
        else:
            normalized = body.replace(",", "")
        val = Decimal(prefix + normalized)
        return [(val, _decimals_of(val))]

    if body.count(",") >= 2:
        val = Decimal(prefix + body.replace(",", ""))
        return [(val, 0)]

    if body.count(".") >= 2:
        val = Decimal(prefix + body.replace(".", ""))
        return [(val, 0)]

    if _SINGLE_GROUPED_RE.fullmatch(body):
        as_decimal = Decimal(prefix + body.replace(",", "."))
        as_grouped = Decimal(prefix + body.replace(",", "").replace(".", ""))
        return [(as_decimal, _decimals_of(as_decimal)), (as_grouped, 0)]

    val = Decimal(prefix + body.replace(",", "."))
    return [(val, _decimals_of(val))]


def _matches_target(
    cand: Decimal,
    decimals: int,
    target: Decimal,
    *,
    unsigned: bool,
    pct_scale: bool,
) -> bool:
    candidates = [target, -target] if (target < 0 and unsigned) else [target]
    for expected in candidates:
        if cand == expected:
            return True
        if decimals < 0 or expected == expected.to_integral_value():
            continue
        mag = abs(expected)
        min_decimals = 2 if mag < 1 else (0 if mag >= (10 if pct_scale else 100) else 1)
        if decimals < min_decimals:
            continue
        quantum = Decimal(10) ** (-decimals)
        if expected.quantize(quantum, rounding=ROUND_HALF_UP) == cand:
            return True
        if expected.quantize(quantum, rounding=ROUND_HALF_EVEN) == cand:
            return True
    return False


def _is_grounded(
    interpretations: Sequence[tuple[Decimal, int]],
    *,
    cand_is_pct: bool,
    unsigned: bool,
    scale: Decimal | None,
    grounded: Sequence[_GroundedNumber],
) -> bool:
    for cand, decimals in interpretations:
        effective = cand * scale if scale is not None else cand
        effective_decimals = -1 if scale is not None else decimals
        for item in grounded:
            if cand_is_pct:
                if item.is_pct:
                    if _matches_target(
                        effective,
                        effective_decimals,
                        item.value,
                        unsigned=unsigned,
                        pct_scale=True,
                    ):
                        return True
                elif 0 <= item.value <= 1:
                    if _matches_target(
                        effective,
                        effective_decimals,
                        item.value * 100,
                        unsigned=unsigned,
                        pct_scale=True,
                    ):
                        return True
            else:
                if _matches_target(
                    effective,
                    effective_decimals,
                    item.value,
                    unsigned=unsigned,
                    pct_scale=False,
                ):
                    return True
    return False


def ungrounded_numbers(text: str, tool_results: Sequence[object]) -> list[str]:
    """Return numeric tokens in `text` not grounded in `tool_results`, deduplicated in order.

    Accepts Vietnamese and English grouping (`1.234.567` / `1,234,567`), `,` or `.` decimals,
    `%` and ratio forms, and tool-style rounding. Ignores non-fact numbers: dates (`YYYY-MM-DD`,
    `DD/MM/YYYY`), times, rule/decision codes (`T1`, `D-008`, `fx_v1`), legal references (`Điều 9`,
    `khoản 2`, `14/2022/QH15`, `Article 25`), and list ordinals (`1.`, `thứ 2`, `1st`).
    """
    grounded: list[_GroundedNumber] = []
    masked_ids: set[str] = set()
    for item in tool_results:
        payload = loads(to_json(item))
        _collect_tool_evidence(payload, "", grounded, masked_ids)

    cleaned = unicodedata.normalize("NFC", text).replace("\u00a0", " ")
    for masked in sorted(masked_ids, key=len, reverse=True):
        cleaned = cleaned.replace(masked, " ")
    for pattern in _NON_FACT_PATTERNS:
        cleaned = pattern.sub(" ", cleaned)

    ungrounded: list[str] = []
    seen: set[str] = set()
    for match in _PROSE_TOKEN.finditer(cleaned):
        sign = match.group("sign") or ""
        body = match.group("body")
        cand_is_pct = bool(match.group("pct"))
        scale_raw = match.group("short_scale") or match.group("word_scale")
        scale = _SCALE_WORDS[scale_raw.casefold()] if scale_raw else None
        interpretations = _parse_body(body, sign)
        if not interpretations or not _is_grounded(
            interpretations,
            cand_is_pct=cand_is_pct,
            unsigned=(sign == ""),
            scale=scale,
            grounded=grounded,
        ):
            token = match.group(0).strip()
            if token not in seen:
                seen.add(token)
                ungrounded.append(token)
    return ungrounded
