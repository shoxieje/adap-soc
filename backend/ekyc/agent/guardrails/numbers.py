"""Shared number matching and number-provenance checks for onboarding, investigator, and assistant.

- `number_matches`: exact single-quote match against a known numeric field (onboarding explainer,
  assistant evidence facts). Rejects ambiguous single-separator grouping (`1,200`, `1.000`).
- `numbers_come_from_tools`: strict spelling provenance used by the alert investigator (S-3).
- `ungrounded_numbers`: prose provenance against JSON-able tool results for the reviewer assistant.
  Accepts Vietnamese and English grouping (`1.234.567` / `1,234,567`), decimal `,` or `.`, `%`
  and ratio forms, and tool-style rounding. Checks calendar dates separately from counts.
"""

import math
import re
import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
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
_CLOCK_TIME = (
    r"(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:[.,]\d+)?)?"
    r"(?:[Zz]|[+-]\d{2}:?\d{2})?"
)
_TIME_TOKEN = re.compile(rf"\b{_CLOCK_TIME}\b")
_ENGLISH_MONTHS: Sequence[str] = (
    "january february march april may june july august september october november december"
).split()
_MONTH_TOKEN = (
    "|".join(
        month if len(month) == 3 else f"{month}|{month[:3]}"
        for month in _ENGLISH_MONTHS
    )
    + "|sept"
)
_DATE_TOKEN = re.compile(
    rf"\b(?P<iso>\d{{4}}-\d{{2}}-\d{{2}})(?:[Tt ]{_CLOCK_TIME})?\b|"
    r"\b(\d{1,2})(?P<date_sep>[/.])(\d{1,2})(?P=date_sep)(\d{4})\b|"
    r"\b(?:(?:ngày|ngay)\s+)?(\d{1,2})\s+(?:tháng|thang)\s+(\d{1,2})"
    r"\s+(?:(?:năm|nam)\s+)?(\d{4})\b|"
    rf"\b({_MONTH_TOKEN})\.?\s+(\d{{1,2}}),?\s+(\d{{4}})\b|"
    rf"\b(\d{{1,2}})\s+({_MONTH_TOKEN})\.?\s+(\d{{4}})\b",
    flags=re.IGNORECASE,
)


def date_mentions(text: str) -> Iterator[tuple[re.Match[str], date | None]]:
    """Yield date spans and calendar days. Invalid dates yield None."""
    for match in _DATE_TOKEN.finditer(unicodedata.normalize("NFC", text)):
        (
            iso,
            num_day,
            _,
            num_month,
            num_year,
            vi_day,
            vi_month,
            vi_year,
            m1,
            d1,
            y1,
            d2,
            m2,
            y2,
        ) = match.groups()
        try:
            if iso:
                day = date.fromisoformat(iso)
            elif num_day or vi_day:
                day = date(
                    int(num_year or vi_year),
                    int(num_month or vi_month),
                    int(num_day or vi_day),
                )
            else:
                month = next(
                    i
                    for i, name in enumerate(_ENGLISH_MONTHS, 1)
                    if name.startswith((m1 or m2).lower())
                )
                day = date(int(y1 or y2), month, int(d1 or d2))
        except ValueError:
            yield match, None
        else:
            yield match, day


_RANGE_FIELDS = (
    ("start_date", "end_date"),
    ("start", "end"),
    ("first_date", "last_date"),
)


def _date_field(value: object) -> date | None:
    if isinstance(value, str):
        for match, day in date_mentions(value):
            if match[0] == value:
                return day
    return None


def _collect_tool_dates(
    value: object, days: set[date], ranges: list[tuple[date, date]]
) -> None:
    if isinstance(value, Mapping):
        for start_field, end_field in _RANGE_FIELDS:
            start = _date_field(value.get(start_field))
            end = _date_field(value.get(end_field))
            if start is not None and end is not None and start <= end:
                ranges.append((start, end))
        for item in value.values():
            _collect_tool_dates(item, days, ranges)
    elif isinstance(value, list):
        for item in value:
            _collect_tool_dates(item, days, ranges)
    elif isinstance(value, str):
        days.update(
            day
            for _, day in date_mentions(_blank(value, _REFERENCE_PATTERNS))
            if day is not None
        )


# Non-fact spans stripped before scanning prose for factual numbers.
# The document number is an identifier, but its year can ground a shortened citation.
_DOCUMENT_NUMBER = re.compile(r"\b\d{1,4}/(?P<year>\d{4})/[A-Za-zĐđ][A-Za-zĐđ0-9-]*\b")
_REFERENCE_PATTERNS: tuple[re.Pattern[str], ...] = (
    # A hexadecimal model checksum is an identifier, including its leading digits.
    re.compile(r"\b(?=[a-f0-9]*[a-f])[a-f0-9]{64}\b", re.IGNORECASE),
    re.compile(r"https?://[^\s<>()\[\]{}`]+", re.IGNORECASE),
    # Local links and stable corpus refs: /laws/LPCRT_2022#LPCRT_2022/D28/K2.
    re.compile(r"/laws/[\w-]+(?:#[\w/-]+)?", re.IGNORECASE),
    re.compile(
        r"\b[A-Z][A-Z0-9_]+/(?:C[IVXLCDM]+(?:/M\d+)?|"
        r"D\d+[a-z]?(?:/K\d+[a-z]?(?:/P(?:dd|[a-z]))?)?)(?![\w/])",
        re.IGNORECASE,
    ),
    # Vietnamese legal document numbers: 14/2022/QH15, 27/2025/TT-NHNN, 11/2023/QĐ-TTg
    _DOCUMENT_NUMBER,
)

_NON_FACT_PATTERNS: tuple[re.Pattern[str], ...] = (
    _TIME_TOKEN,
    # Hyphenated rule/decision/model codes: D-008, D-049, AML-1, aml-1/r02, S-13
    re.compile(r"\b[A-Za-zĐđ]{1,6}-\d+(?:[./-][A-Za-z0-9]+)*\b"),
    re.compile(r"\b(?:mô hình|mo hinh|model)\s+#\d+(?!\w|[.,]\d)", re.IGNORECASE),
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
_ROUNDED_SCALE_WORDS = frozenset({"million", "billion", "triệu", "tỷ"})

_PROSE_TOKEN = re.compile(
    r"(?<!\w)"
    r"(?P<sign>(?<![\w%])[-+\u2212])?"
    r"(?P<body>"
    r"\d+(?:[.,]\d+)?[eE][+-]?\d+|"
    r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?(?!\d|[.,]\d)|"
    r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?(?!\d|[.,]\d)|"
    r"[1-9]\d{0,2}(?: \d{3})+(?:[.,]\d+)?(?!\d|[.,]\d)|"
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
        value = unicodedata.normalize("NFC", value)
        stripped = value.strip()
        if _DECIMAL_STR.fullmatch(stripped):
            try:
                numbers.append(_GroundedNumber(Decimal(stripped), _is_pct_field(field)))
            except InvalidOperation:
                pass
            return
        for masked in _MASKED_ID_RE.findall(value):
            masked_ids.add(masked)
        if field == "doc_number" and (document := _DOCUMENT_NUMBER.fullmatch(stripped)):
            numbers.append(_GroundedNumber(Decimal(document["year"]), False))
        elif field == "issued" and (issued := _date_field(stripped)):
            numbers.append(_GroundedNumber(Decimal(issued.year), False))
        prose = _blank(value, (*_REFERENCE_PATTERNS, _DATE_TOKEN, *_NON_FACT_PATTERNS))
        for match in _PROSE_TOKEN.finditer(prose):
            if match.end() < len(prose) and re.match(r"\w", prose[match.end()]):
                continue
            scale = _SCALE_WORDS.get(
                (match["short_scale"] or match["word_scale"] or "").casefold(),
                Decimal(1),
            )
            for number, _ in _parse_body(match["body"], match["sign"] or ""):
                numbers.append(_GroundedNumber(number * scale, bool(match["pct"])))


def _blank(text: str, patterns: Sequence[re.Pattern[str]]) -> str:
    for pattern in patterns:
        text = pattern.sub(lambda match: " " * len(match[0]), text)
    return text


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
    scale: Decimal | None = None,
) -> bool:
    if scale is not None:
        target /= scale
    candidates = [target, -target] if (target < 0 and unsigned) else [target]
    for expected in candidates:
        if cand == expected:
            return True
        if not 0 <= decimals < _decimals_of(expected):
            continue
        if scale is None:
            mag = abs(expected)
            min_decimals = (
                2 if mag < 1 else (0 if mag >= (10 if pct_scale else 100) else 1)
            )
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
    round_scaled: bool,
    grounded: Sequence[_GroundedNumber],
) -> bool:
    for cand, decimals in interpretations:
        if scale is not None and not round_scaled:
            decimals = -1
        for item in grounded:
            target = item.value
            if cand_is_pct and not item.is_pct:
                if not 0 <= target <= 1:
                    continue
                target *= 100
            if _matches_target(
                cand,
                decimals,
                target,
                unsigned=unsigned,
                pct_scale=cand_is_pct,
                scale=scale,
            ):
                return True
    return False


_DISPLAY_DIGITS = 4


def display_value(value: object) -> object:
    """A tool value as a reader sees it, for the model's copy of the results.

    A money string (`"6035579638.46"`) from 1,000 up loses its cents. A float keeps four
    significant digits and, from 1,000 up, none after the point. Every other value is
    unchanged. `ungrounded_numbers` grounds the result, and any coarser rounding of it,
    against the raw value.
    """
    if isinstance(value, str) and "." in value and _DECIMAL_STR.fullmatch(value):
        amount = Decimal(value)
        if abs(amount) < 1000:
            return value
        return str(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    if isinstance(value, float) and math.isfinite(value) and value != 0:
        number = Decimal(str(value))
        size = abs(number)
        decimals = 0 if size >= 1000 else max(0, _DISPLAY_DIGITS - 1 - size.adjusted())
        if decimals >= _decimals_of(number):
            return value
        rounded = number.quantize(Decimal(10) ** -decimals, rounding=ROUND_HALF_UP)
        return int(rounded) if decimals == 0 else float(rounded)
    return value


def ungrounded_numbers(
    text: str, tool_results: Sequence[object], *, user_text: str = ""
) -> list[str]:
    """Return ungrounded numeric and date tokens, deduplicated in order.

    Numbers use tool data. Dates use returned days, inclusive tool ranges, and dates
    mentioned in this user turn. Times, model names, rule codes, legal references and ordinals are ignored.
    """
    grounded: list[_GroundedNumber] = []
    masked_ids: set[str] = set()
    days = {
        day
        for _, day in date_mentions(_blank(user_text, _REFERENCE_PATTERNS))
        if day is not None
    }
    ranges: list[tuple[date, date]] = []
    for item in tool_results:
        payload = loads(to_json(item))
        _collect_tool_evidence(payload, "", grounded, masked_ids)
        _collect_tool_dates(payload, days, ranges)

    cleaned = unicodedata.normalize("NFC", text).replace("\u00a0", " ")
    cleaned = _blank(cleaned, _REFERENCE_PATTERNS)
    ungrounded: list[tuple[int, str]] = []
    for match, day in date_mentions(cleaned):
        if day is None or (
            day not in days and not any(start <= day <= end for start, end in ranges)
        ):
            ungrounded.append((match.start(), match[0]))
    # Keep positions so date and number failures are reported in reading order.
    cleaned = _DATE_TOKEN.sub(lambda match: " " * len(match[0]), cleaned)
    for masked in sorted(masked_ids, key=len, reverse=True):
        cleaned = cleaned.replace(masked, " " * len(masked))
    cleaned = _blank(cleaned, _NON_FACT_PATTERNS)

    for match in _PROSE_TOKEN.finditer(cleaned):
        sign = match.group("sign") or ""
        body = match.group("body")
        cand_is_pct = bool(match.group("pct"))
        scale_word = (
            match.group("short_scale") or match.group("word_scale") or ""
        ).casefold()
        interpretations = _parse_body(body, sign)
        if not interpretations or not _is_grounded(
            interpretations,
            cand_is_pct=cand_is_pct,
            unsigned=(sign == ""),
            scale=_SCALE_WORDS.get(scale_word),
            round_scaled=scale_word in _ROUNDED_SCALE_WORDS,
            grounded=grounded,
        ):
            ungrounded.append((match.start(), match[0].strip()))
    return list(dict.fromkeys(token for _, token in sorted(ungrounded)))
