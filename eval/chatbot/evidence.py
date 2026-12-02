"""Independently check the copilot's field citations against captured tool JSON."""

import re
from collections.abc import Iterator, Mapping, Sequence
from decimal import Decimal
from html import unescape
from typing import Any

LEGAL_TOOLS = {"get_legal_article", "search_legal_articles", "list_legal_documents"}
KNOWLEDGE_TOOLS = {
    "get_aml_rule_detail",
    "list_aml_rules",
    "lookup_banking_term",
    *LEGAL_TOOLS,
}
_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d+)?)(?:[Ee][+-]?\d+)?")
_STANDALONE_NUMBER = re.compile(r"(?<![\w.-])\d+(?:[.,]\d+)?(?![\w-]|\.\d)")
_PROSE_TOKEN = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}|[+-]?(?:[0-9]{1,3}(?:[ ,][0-9]{3})+\.[0-9]+|"
    r"[0-9]{1,3}(?:[ .][0-9]{3})+,[0-9]+|[0-9]{1,3}(?: [0-9]{3})+|"
    r"[0-9]+(?:[.,][0-9]+)?)(?:[eE][+-]?[0-9]+)?(?: ?%)?"
)
_CITATION = re.compile(r"- `(\w+)\[(\d+)\]\.([\w.\[\]]+)`: (.+)")
_TOKENS = re.compile(r"(\w+)|\[(\d+)\]")
_ESCAPED = re.compile(r"\\([\\`*_{}\[\]()~|])")
_SEMANTIC = {
    "get_aml_rule_detail": ("exact_logic", "reviewer_guidance"),
    "list_aml_rules": ("threshold_summary", "name_vi"),
    "lookup_banking_term": ("definition_vi", "relevance_in_system"),
    "get_legal_article": ("heading", "text"),
    "search_legal_articles": ("heading", "text"),
    "list_legal_documents": ("title",),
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
            yield from _leaves(child, key)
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


def _prose_evidence(
    answer: str, outputs: Sequence[Mapping[str, Any]]
) -> tuple[int, list[str], set[str]]:
    remaining = _plain(answer)
    candidates: set[tuple[Decimal, bool]] = set()
    literals, knowledge = set(), set()
    for output in outputs:
        name = output.get("tool_name")
        result = output.get("result", {})
        if result.get("status") != "ok":
            continue
        for field, value in _leaves(result.get("data", {})):
            if _numeric(value):
                candidates.add((Decimal(str(value)), "_pct" in field))
            elif isinstance(value, str) and value.strip():
                text = " ".join(value.split())
                excerpts = [text, *re.split(r"(?<=[.!?])\s+", text)]
                for excerpt in excerpts:
                    excerpt = excerpt.rstrip(".!?")
                    if any(char.isdecimal() for char in excerpt):
                        literals.add(excerpt)
                    if (
                        name in _SEMANTIC
                        and field in _SEMANTIC[name]
                        and excerpt in remaining
                    ):
                        knowledge.add(name)
            if field.endswith("_usd_estimate_fx_v1"):
                literals.add("fx_v1")
    for literal in sorted(literals, key=len, reverse=True):
        remaining = re.sub(rf"(?<!\w){re.escape(literal)}(?!\w)", "", remaining)
    tokens = _PROSE_TOKEN.findall(remaining.replace("\u00a0", " "))
    errors = []
    for token in tokens:
        value = token.removesuffix("%").strip().replace(" ", "")
        if "," in value and "." in value:
            decimal_separator = "," if value.rindex(",") > value.rindex(".") else "."
            grouping_separator = "." if decimal_separator == "," else ","
            value = value.replace(grouping_separator, "").replace(
                decimal_separator, "."
            )
        else:
            value = value.replace(",", ".")
        if (
            not _numeric(value)
            or (Decimal(value), token.endswith("%")) not in candidates
        ):
            errors.append(token)
    return len(tokens), errors, knowledge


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
    answer = str(response.get("answer_markdown", ""))
    lines = answer.splitlines()
    if lines and not any(_CITATION.fullmatch(line) for line in lines):
        numeric_total, numeric_errors, knowledge_seen = _prose_evidence(answer, outputs)
        lines = []
        if not response.get("citations"):
            evidence_errors.append("missing_source_citations")

    for line in lines:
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
        (output["tool_name"], row)
        for output in outputs
        if output.get("result", {}).get("status") == "ok"
        for row in (output["result"]["data"], *_rows(output["result"]["data"]))
    ]
    for index, row in enumerate(table.get("rows", [])):
        numbers = sum(_numeric(str(value).removesuffix("%")) for value in row.values())
        numeric_total += numbers
        matches = {
            name
            for name, source in source_rows
            if all(
                _matches(value, source.get(field), field)
                for field, value in row.items()
            )
        }
        if "text" in row or "title" in row:
            knowledge_seen.update(matches & LEGAL_TOOLS)
        if not matches:
            evidence_errors.append(f"table.row[{index}]")
            if numbers:
                numeric_errors.extend([f"table.row[{index}]"] * numbers)
    return numeric_total, numeric_errors, evidence_errors, knowledge_seen
