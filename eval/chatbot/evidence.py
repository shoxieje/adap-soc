"""Numeric grounding checks for reviewer copilot answers and structured blocks.

Every number shown in `answer_markdown` or structured `blocks` must be traceable to
the captured tool outputs of that same turn. Works for both cited-line responses and
natural-language prose from a model-driven tool loop.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation
from html import unescape
from typing import Any

_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d+)?)(?:[Ee][+-]?\d+)?")
_PROSE_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_])(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|[+-]?(?:[0-9]{1,3}(?:[ ,][0-9]{3})+\.[0-9]+|"
    r"[0-9]{1,3}(?:[ .][0-9]{3})+,[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+|"
    r"[0-9]{1,3}(?: [0-9]{3})+|[0-9]{1,3}(?:\.[0-9]{3}){2,}|"
    r"[0-9]+(?:[.,][0-9]+)?)(?:[eE][+-]?[0-9]+)?(?:[ \u00a0]?%)?)"
)
_CITATION = re.compile(r"- `(\w+)\[(\d+)\]\.([\w.\[\]]+)`: (.+)")
_TOKENS = re.compile(r"(\w+)|\[(\d+)\]")
_ESCAPED = re.compile(r"\\([\\`*_{}\[\]()~|])")
_ORDERED_LIST_PREFIX = re.compile(r"(?m)^\s*\d+[.)]\s+")
_CODE_IDENTIFIER = re.compile(
    r"\b(?:[A-Za-z][A-Za-z0-9_/-]*\d+[A-Za-z0-9_/-]*|\d+/\d+/[A-Za-zÀ-ỹĐđ0-9_-]+)\b"
)
_MASKED_ACCOUNT = re.compile(r"\b\d{1,4}/\*{2,}(\d{3,4})\b")
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_PCT_FIELD_HINTS = ("_pct", "rate", "share", "ratio", "delta")


def _read(data: Any, path: str) -> Any:
    for key, index in _TOKENS.findall(path):
        try:
            data = data[key] if key else data[int(index)]
        except KeyError, TypeError, IndexError:
            return None
    return data


def _numeric(value: Any) -> bool:
    return not isinstance(value, bool) and bool(_NUMBER.fullmatch(str(value)))


def _parse_decimal(raw: str) -> Decimal | None:
    """Parse standard, US-grouped (`1,234.56`), or VN/EU-grouped (`400.000.000` / `1.234,56`) numbers."""
    token = raw.removesuffix("%").strip().replace("\u00a0", "").replace(" ", "")
    if not token:
        return None
    if "," in token and "." in token:
        decimal_sep = "," if token.rindex(",") > token.rindex(".") else "."
        group_sep = "." if decimal_sep == "," else ","
        token = token.replace(group_sep, "").replace(decimal_sep, ".")
    elif token.count(".") > 1:
        token = token.replace(".", "")
    elif token.count(",") > 1:
        token = token.replace(",", "")
    elif "," in token:
        # `1,234` with 3 trailing digits is thousands grouping when preceded by 1-3 digits,
        # otherwise Vietnamese decimal comma (`0,05` or `12,5`).
        left, right = token.split(",", 1)
        if re.fullmatch(r"[+-]?\d{1,3}", left) and re.fullmatch(r"\d{3}", right):
            token = left + right
        else:
            token = left + "." + right
    try:
        return Decimal(token)
    except InvalidOperation:
        return None


def _matches_cited(actual: Any, expected: Any, field: str) -> bool:
    if isinstance(expected, bool):
        if isinstance(actual, bool):
            return actual is expected
        return unescape(_ESCAPED.sub(r"\1", str(actual))) == (
            "Có" if expected else "Không"
        )
    if _numeric(expected):
        if isinstance(actual, int | float) and not isinstance(actual, bool):
            return Decimal(str(actual)) == Decimal(str(expected))
        candidate = unescape(_ESCAPED.sub(r"\1", str(actual)))
        normalized = candidate.removesuffix("%") if "_pct" in field else candidate
        parsed = _parse_decimal(normalized)
        return parsed is not None and parsed == Decimal(str(expected))
    candidate = unescape(_ESCAPED.sub(r"\1", str(actual)))
    if isinstance(expected, list):
        return all(
            isinstance(item, str) for item in expected
        ) and candidate == " · ".join(expected)
    return isinstance(expected, str) and " ".join(candidate.split()) == " ".join(
        expected.split()
    )


def _leaves(value: Any, field: str = "") -> Iterator[tuple[str, Any]]:
    if isinstance(value, Mapping):
        for key, child in value.items():
            yield from _leaves(child, str(key))
    elif isinstance(value, list):
        for child in value:
            yield from _leaves(child, field)
    else:
        yield field, value


def _rows(value: Any) -> Iterator[Mapping[str, Any]]:
    if isinstance(value, Mapping):
        for child in value.values():
            yield from _rows(child)
    elif isinstance(value, list):
        for row in value:
            if isinstance(row, Mapping):
                yield row


def _plain(text: str) -> str:
    return unescape(_ESCAPED.sub(r"\1", text.replace("**", "").replace("`", "")))


def _is_pct_field(field: str) -> bool:
    lower = field.lower()
    return any(hint in lower for hint in _PCT_FIELD_HINTS)


def _decimal_places(value: Decimal) -> int:
    exp = value.as_tuple().exponent
    return -exp if isinstance(exp, int) and exp < 0 else 0


def _matches_rounded(candidate: Decimal, source: Decimal) -> bool:
    """Allow rounding a finer tool decimal (e.g. 0.0529163...) to >= 2 decimal places."""
    if candidate == source:
        return True
    cand_dp = _decimal_places(candidate)
    src_dp = _decimal_places(source)
    if cand_dp < 2 or src_dp <= cand_dp:
        return False
    quantum = Decimal(10) ** -cand_dp
    return (
        source.quantize(quantum, rounding=ROUND_HALF_UP) == candidate
        or source.quantize(quantum, rounding=ROUND_HALF_EVEN) == candidate
    )


def _collect_grounding_pool(
    outputs: Sequence[Mapping[str, Any]],
) -> tuple[set[Decimal], set[Decimal], set[str], set[str]]:
    """Collect grounded plain numbers, percentage numbers, verbatim literals, and account suffixes."""
    plain_numbers: set[Decimal] = set()
    pct_numbers: set[Decimal] = set()
    literals: set[str] = set()
    account_suffixes: set[str] = set()

    for output in outputs:
        result = output.get("result", {})
        status = result.get("status")
        meta = result.get("meta")
        if isinstance(meta, Mapping):
            avail = meta.get("available_date_range")
            if isinstance(avail, Mapping):
                for v in avail.values():
                    if isinstance(v, str) and v.strip():
                        literals.add(v.strip())
            for meta_key in ("fx_version", "run_id"):
                mv = meta.get(meta_key)
                if isinstance(mv, str) and mv.strip():
                    literals.add(mv.strip())
            note = meta.get("note")
            if isinstance(note, str) and note.strip():
                for iso_date in _ISO_DATE.findall(note):
                    literals.add(iso_date)

        if status in ("empty", "not_found"):
            data = result.get("data", {})
            if isinstance(data, Mapping):
                err_msg = data.get("error")
                if isinstance(err_msg, str):
                    for iso_date in _ISO_DATE.findall(err_msg):
                        literals.add(iso_date)
                    for ident in _CODE_IDENTIFIER.findall(err_msg):
                        literals.add(ident)
                for ref_key in ("suggested_refs", "suggested_rule_ids", "valid_values"):
                    items = data.get(ref_key)
                    if isinstance(items, list):
                        for item in items:
                            if isinstance(item, str) and item.strip():
                                literals.add(item.strip())
            continue

        if status != "ok":
            continue

        for field, value in _leaves(result.get("data", {})):
            if field.endswith("_usd_estimate_fx_v1"):
                literals.add("fx_v1")
            if _numeric(value):
                dec = Decimal(str(value))
                if _is_pct_field(field):
                    pct_numbers.add(dec)
                    if Decimal(0) <= dec <= Decimal(1) and "ratio" in field.lower():
                        pct_numbers.add(dec * Decimal(100))
                plain_numbers.add(dec)
            elif isinstance(value, str) and value.strip():
                text = " ".join(value.split())
                if _ISO_DATE.fullmatch(text):
                    literals.add(text)
                if re.fullmatch(r"\d{1,4}/\d{4,}", text):
                    literals.add(text)
                    digits = text.split("/", 1)[1]
                    account_suffixes.add(digits[-3:])
                    account_suffixes.add(digits[-4:])
                # Collect code-like identifiers (rule IDs, legal doc numbers, refs, model versions)
                for ident in _CODE_IDENTIFIER.findall(text):
                    literals.add(ident)
                # Collect verbatim sentences and numbers embedded in knowledge/legal prose
                excerpts = [text, *re.split(r"(?<=[.!?])\s+", text)]
                for excerpt in excerpts:
                    cleaned = excerpt.rstrip(".!?")
                    if any(ch.isdecimal() for ch in cleaned):
                        literals.add(cleaned)
                for tok in _PROSE_TOKEN.findall(text):
                    if _ISO_DATE.fullmatch(tok):
                        literals.add(tok)
                        continue
                    parsed = _parse_decimal(tok)
                    if parsed is not None:
                        if tok.endswith("%"):
                            pct_numbers.add(parsed)
                        else:
                            plain_numbers.add(parsed)

    return plain_numbers, pct_numbers, literals, account_suffixes


def _is_grounded_token(
    token: str,
    plain_numbers: set[Decimal],
    pct_numbers: set[Decimal],
    literals: set[str],
) -> bool:
    if token in literals:
        return True
    parsed = _parse_decimal(token)
    if parsed is None:
        return False
    is_pct = token.endswith("%")
    pool = pct_numbers if is_pct else plain_numbers
    if any(_matches_rounded(parsed, src) for src in pool):
        return True
    # Also allow `0.78` ratio displayed as `78%` if present in pct_numbers (handled above),
    # or exact percentage field displayed without `%` (already added to plain_numbers).
    return False


def _prose_grounding(
    answer: str,
    outputs: Sequence[Mapping[str, Any]],
) -> tuple[int, list[str]]:
    plain_numbers, pct_numbers, literals, account_suffixes = _collect_grounding_pool(
        outputs
    )
    raw = answer
    # Strip masked account IDs before `_plain` removes markdown `**` pairs.
    if account_suffixes:

        def _strip_masked(match: re.Match[str]) -> str:
            return "" if match.group(1) in account_suffixes else match.group(0)

        raw = _MASKED_ACCOUNT.sub(_strip_masked, raw)

    remaining = _ORDERED_LIST_PREFIX.sub("", _plain(raw))

    for literal in sorted(literals, key=len, reverse=True):
        remaining = re.sub(rf"(?<!\w){re.escape(literal)}(?!\w)", "", remaining)

    tokens = _PROSE_TOKEN.findall(remaining.replace("\u00a0", " "))
    errors = [
        tok
        for tok in tokens
        if not _is_grounded_token(tok, plain_numbers, pct_numbers, literals)
    ]
    return len(tokens), errors


def check_numeric_grounding(
    response: Mapping[str, Any],
    outputs: Sequence[Mapping[str, Any]],
) -> tuple[int, list[str], list[str]]:
    """Verify every number in `answer_markdown` and `blocks` against that turn's tool outputs.

    Returns `(numeric_total, ungrounded_numbers, block_errors)`.
    """
    status = response.get("status")
    answer = str(response.get("answer_markdown", ""))

    if status == "refused":
        return 0, [], []

    if status != "ok":
        # `empty` responses may quote dates from `meta.available_date_range`, but must not
        # invent numeric statistics.
        return (*_prose_grounding(answer, outputs), [])

    numeric_total = 0
    ungrounded: list[str] = []
    block_errors: list[str] = []

    lines = [line for line in answer.splitlines() if line.strip()]
    has_cited_lines = any(_CITATION.fullmatch(line) for line in lines)

    if lines and not has_cited_lines:
        numeric_total, ungrounded = _prose_grounding(answer, outputs)
        lines = []

    for line in lines:
        match = _CITATION.fullmatch(line)
        if not match:
            # Mixed prose line beside cited lines: check its numbers against the tool pool
            n_tot, n_err = _prose_grounding(line, outputs)
            numeric_total += n_tot
            ungrounded.extend(n_err)
            continue
        tool, index, path, actual = match.groups()
        source = outputs[int(index)] if int(index) < len(outputs) else {}
        result = source.get("result", {})
        expected = (
            _read(result.get("data", {}), path)
            if source.get("tool_name") == tool and result.get("status") == "ok"
            else None
        )
        field = path.split(".")[-1]
        valid = _matches_cited(actual, expected, field)
        if _numeric(expected) or _numeric(actual.removesuffix("%")):
            numeric_total += 1
            if not valid:
                ungrounded.append(f"{tool}[{index}].{path}")
        if not valid:
            block_errors.append(f"{tool}[{index}].{path}")

    source_rows = [
        (output["tool_name"], row)
        for output in outputs
        if output.get("result", {}).get("status") == "ok"
        for row in (output["result"]["data"], *_rows(output["result"]["data"]))
    ]
    plain_numbers, pct_numbers, _literals, _suffixes = _collect_grounding_pool(outputs)
    all_block_numbers = plain_numbers | pct_numbers

    for b_idx, block in enumerate(response.get("blocks", [])):
        if not isinstance(block, Mapping):
            continue
        kind = block.get("kind")
        if kind == "table":
            for r_idx, row in enumerate(block.get("rows", [])):
                numbers = sum(
                    _numeric(str(value).removesuffix("%"))
                    for value in row.values()
                    if value is not None
                )
                numeric_total += numbers
                matches = {
                    name
                    for name, source in source_rows
                    if all(
                        (value is None and source.get(field) is None)
                        or _matches_cited(value, source.get(field), field)
                        for field, value in row.items()
                    )
                }
                if not matches:
                    block_errors.append(f"block[{b_idx}].row[{r_idx}]")
                    if numbers:
                        ungrounded.extend([f"block[{b_idx}].row[{r_idx}]"] * numbers)
        elif kind == "kpi":
            for i_idx, item in enumerate(block.get("items", [])):
                val = item.get("value")
                if _numeric(val):
                    numeric_total += 1
                    dec_val = Decimal(str(val))
                    if not any(_matches_rounded(dec_val, s) for s in all_block_numbers):
                        tag = f"block[{b_idx}].kpi[{i_idx}]"
                        ungrounded.append(tag)
                        block_errors.append(tag)
                delta = item.get("delta_pct")
                if delta is not None and _numeric(delta):
                    numeric_total += 1
                    dec_delta = Decimal(str(delta))
                    if not any(
                        _matches_rounded(dec_delta, s) for s in all_block_numbers
                    ):
                        tag = f"block[{b_idx}].kpi[{i_idx}].delta"
                        ungrounded.append(tag)
                        block_errors.append(tag)
                if note := item.get("note"):
                    n_tot, n_err = _prose_grounding(str(note), outputs)
                    numeric_total += n_tot
                    ungrounded.extend(n_err)
                    if n_err:
                        block_errors.append(f"block[{b_idx}].kpi[{i_idx}].note")
        elif kind == "series":
            for p_idx, point in enumerate(block.get("points", [])):
                val = point.get("value")
                if _numeric(val):
                    numeric_total += 1
                    dec_val = Decimal(str(val))
                    if not any(_matches_rounded(dec_val, s) for s in all_block_numbers):
                        tag = f"block[{b_idx}].series[{p_idx}]"
                        ungrounded.append(tag)
                        block_errors.append(tag)
                delta = point.get("delta_pct")
                if delta is not None and _numeric(delta):
                    numeric_total += 1
                    dec_delta = Decimal(str(delta))
                    if not any(
                        _matches_rounded(dec_delta, s) for s in all_block_numbers
                    ):
                        tag = f"block[{b_idx}].series[{p_idx}].delta"
                        ungrounded.append(tag)
                        block_errors.append(tag)

    return numeric_total, ungrounded, block_errors
