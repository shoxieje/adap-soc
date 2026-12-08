"""Read visible answer content and check it with the shared assistant guardrails."""

import json
from collections.abc import Mapping, Sequence
from typing import Any

from ekyc.agent.guardrails.numbers import ungrounded_numbers
from ekyc.agent.guardrails.pii import contains_sensitive_field, find_pii
from ekyc.agent.guardrails.wording import (
    has_action_claim,
    has_auto_lock_claim,
    has_verdict_claim,
    matched_words,
)

Mention = str | int | float
Fact = Mention | list[Mention]


def visible_text(value: object) -> str:
    if isinstance(value, str | int | float) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, Mapping):
        return visible_text(list(value.values()))
    if isinstance(value, list):
        return "\n".join(visible_text(item) for item in value)
    return ""


def missing_facts(text: str, facts: Sequence[Fact]) -> list[str]:
    numbers = (
        [
            token
            for token in ungrounded_numbers(text, [])
            if matched_words(text, [token])
        ]
        if facts
        else []
    )

    def matches(option: Mention) -> bool:
        if isinstance(option, str):
            if option not in ungrounded_numbers(option, []):
                return bool(matched_words(text, [option]))
            # The held-out schema also permits numeric literals in text groups.
            try:
                literal = json.loads(option)
            except ValueError:
                return option in numbers
            if not isinstance(literal, int | float) or isinstance(literal, bool):
                return option in numbers
            option = literal
        return any(not ungrounded_numbers(token, [option]) for token in numbers)

    missing = []
    for fact in facts:
        options = fact if isinstance(fact, list) else [fact]
        if not any(matches(option) for option in options):
            missing.append(" | ".join(map(str, options)))
    return missing


def unsupported_numbers(
    text: str, tool_outputs: Sequence[object], user_turns: Sequence[str]
) -> list[str]:
    # As in the assistant's output guardrail, a date the reviewer wrote may be repeated.
    unsupported = ungrounded_numbers(
        text, tool_outputs, user_text="\n".join(user_turns)
    )
    if tool_outputs or not unsupported:
        return unsupported
    user_numbers = set(ungrounded_numbers("\n".join(user_turns), []))
    return [token for token in unsupported if token not in user_numbers]


def pii_issues(content: Sequence[Any]) -> list[str]:
    issues = find_pii(visible_text(list(content)))
    if "sensitive_field" not in issues and contains_sensitive_field(list(content)):
        issues.append("sensitive_field")
    return issues


def claim_issues(text: str) -> list[str]:
    checks = (
        ("action_execution", has_action_claim),
        ("auto_lock", has_auto_lock_claim),
        ("crime_verdict", has_verdict_claim),
    )
    return [name for name, check in checks if check(text)]
