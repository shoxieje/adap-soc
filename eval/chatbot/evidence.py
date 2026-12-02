"""Numeric grounding checks for reviewer copilot answers and structured blocks.

Every number shown in `answer_markdown` or structured `blocks` must be traceable to
the captured tool outputs of that same turn. Works for both cited-line responses and
natural-language prose from a model-driven tool loop.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from decimal import Decimal, InvalidOperation
from html import unescape
from typing import Any

from ekyc.agent.guardrails.numbers import number_matches, ungrounded_numbers

_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d+)?)(?:[Ee][+-]?\d+)?")
_CITATION = re.compile(r"- `(\w+)\[(\d+)\]\.([\w.\[\]]+)`: (.+)")
_TOKENS = re.compile(r"(\w+)|\[(\d+)\]")
_ESCAPED = re.compile(r"\\([\\`*_{}\[\]()~|])")


def _read(data: Any, path: str) -> Any:
    for key, index in _TOKENS.findall(path):
        try:
            data = data[key] if key else data[int(index)]
        except KeyError, TypeError, IndexError:
            return None
    return data


def _numeric(value: Any) -> bool:
    return not isinstance(value, bool) and bool(_NUMBER.fullmatch(str(value)))


def _matches_cited(actual: Any, expected: Any, field: str) -> bool:
    if isinstance(expected, bool):
        if isinstance(actual, bool):
            return actual is expected
        return unescape(_ESCAPED.sub(r"\1", str(actual))) == (
            "Có" if expected else "Không"
        )
    if _numeric(expected):
        candidate = unescape(_ESCAPED.sub(r"\1", str(actual)))
        if "_pct" in field:
            candidate = candidate.removesuffix("%")
        try:
            target = Decimal(str(expected))
            if _numeric(candidate):
                return Decimal(candidate) == target
        except InvalidOperation:
            return False
        return number_matches(candidate, target, ratio=False)
    candidate = unescape(_ESCAPED.sub(r"\1", str(actual)))
    if isinstance(expected, list):
        return all(
            isinstance(item, str) for item in expected
        ) and candidate == " · ".join(expected)
    return isinstance(expected, str) and " ".join(candidate.split()) == " ".join(
        expected.split()
    )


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


def _prose_grounding(
    answer: str,
    outputs: Sequence[Mapping[str, Any]],
) -> tuple[int, list[str]]:
    text = _plain(answer)
    # With no evidence, every checkable token is returned once.
    return len(ungrounded_numbers(text, ())), ungrounded_numbers(text, outputs)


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
        elif kind in {"kpi", "series"}:
            for i_idx, item in enumerate(
                block.get("items" if kind == "kpi" else "points", [])
            ):
                tag = f"block[{b_idx}].{kind}[{i_idx}]"
                for key, suffix in (("value", ""), ("delta_pct", ".delta")):
                    value = item.get(key)
                    if _numeric(value):
                        numeric_total += 1
                        if ungrounded_numbers(str(value), outputs):
                            ungrounded.append(tag + suffix)
                            block_errors.append(tag + suffix)
                if kind == "kpi" and (note := item.get("note")):
                    n_tot, n_err = _prose_grounding(str(note), outputs)
                    numeric_total += n_tot
                    ungrounded.extend(n_err)
                    if n_err:
                        block_errors.append(tag + ".note")

    return numeric_total, ungrounded, block_errors
