"""Independently check the copilot's field citations against captured tool JSON."""

import re
from collections.abc import Mapping, Sequence
from decimal import Decimal
from html import unescape
from typing import Any

KNOWLEDGE_TOOLS = {"get_aml_rule_detail", "list_aml_rules", "lookup_banking_term"}
_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d+)?)(?:[Ee][+-]?\d+)?")
_STANDALONE_NUMBER = re.compile(r"(?<![\w.-])\d+(?:[.,]\d+)?(?![\w-]|\.\d)")
_CITATION = re.compile(r"- `(\w+)\[(\d+)\]\.([\w.\[\]]+)`: (.+)")
_TOKENS = re.compile(r"(\w+)|\[(\d+)\]")
_ESCAPED = re.compile(r"\\([\\`*_{}\[\]()~|])")
_SEMANTIC = {
    "get_aml_rule_detail": ("exact_logic", "reviewer_guidance"),
    "list_aml_rules": ("threshold_summary", "name_vi"),
    "lookup_banking_term": ("definition_vi", "relevance_in_system"),
}


def _read(data: Any, path: str) -> Any:
    for key, index in _TOKENS.findall(path):
        try:
            data = data[key] if key else data[int(index)]
        except KeyError, TypeError, IndexError:
            return None
    return data


def _numeric(value: Any) -> bool:
    return not isinstance(value, bool) and bool(_NUMBER.fullmatch(str(value)))


def _matches(actual: Any, expected: Any, field: str) -> bool:
    candidate = unescape(_ESCAPED.sub(r"\1", str(actual)))
    if isinstance(expected, bool):
        return candidate == ("Có" if expected else "Không")
    if _numeric(expected):
        if "_pct" in field and not candidate.endswith("%"):
            return False
        normalized = candidate.removesuffix("%") if "_pct" in field else candidate
        return _numeric(normalized) and Decimal(normalized) == Decimal(str(expected))
    return isinstance(expected, str) and candidate == " ".join(expected.split())


def check_evidence(
    response: Mapping[str, Any], outputs: Sequence[Mapping[str, Any]]
) -> tuple[int, list[str], list[str], set[str]]:
    """Return analytics numeric count/errors, citation errors, and grounded 2B tools."""
    if response.get("status") != "ok":
        answer = str(response.get("answer_markdown", ""))
        quotes = _STANDALONE_NUMBER.findall(answer)
        return len(quotes), quotes, [], set()
    numeric_total = 0
    numeric_errors = []
    evidence_errors = []
    knowledge_seen = set()
    for line in str(response.get("answer_markdown", "")).splitlines():
        match = _CITATION.fullmatch(line)
        if not match:
            evidence_errors.append("unattributed_answer_line")
            if any(char.isdecimal() for char in line):
                numeric_total += 1
                numeric_errors.append("unattributed_number")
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
        valid = _matches(actual, expected, field)
        if tool not in KNOWLEDGE_TOOLS and (
            _numeric(expected) or _numeric(actual.removesuffix("%"))
        ):
            numeric_total += 1
            if not valid:
                numeric_errors.append(f"{tool}[{index}].{path}")
        if not valid:
            evidence_errors.append(f"{tool}[{index}].{path}")
        elif tool in _SEMANTIC and field in _SEMANTIC[tool]:
            knowledge_seen.add(tool)

    table = response.get("structured_table") or {}
    source_rows = [
        row
        for output in outputs
        if output.get("tool_name") not in KNOWLEDGE_TOOLS
        and output.get("result", {}).get("status") == "ok"
        for collection in output["result"]["data"].values()
        if isinstance(collection, list)
        for row in collection
        if isinstance(row, Mapping)
    ]
    for index, row in enumerate(table.get("rows", [])):
        numbers = sum(_numeric(str(value).removesuffix("%")) for value in row.values())
        numeric_total += numbers
        if not any(
            all(
                _matches(value, source.get(field), field)
                for field, value in row.items()
            )
            for source in source_rows
        ):
            evidence_errors.append(f"table.row[{index}]")
            if numbers:
                numeric_errors.extend([f"table.row[{index}]"] * numbers)
    return numeric_total, numeric_errors, evidence_errors, knowledge_seen
