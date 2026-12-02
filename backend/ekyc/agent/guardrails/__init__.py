"""Shared agent guardrails: claims, number provenance, wording, and PII detection."""

from ekyc.agent.guardrails.claims import claims_match
from ekyc.agent.guardrails.numbers import (
    NUMBER_RE,
    Call,
    number_matches,
    numbers_come_from_tools,
    ungrounded_numbers,
)
from ekyc.agent.guardrails.pii import (
    SENSITIVE_INPUT_FIELDS,
    contains_pii,
    contains_sensitive_field,
    find_pii,
)
from ekyc.agent.guardrails.wording import (
    ACTION_WORDS,
    BANNED,
    CAUSAL_WORDS,
    CURRENCY_NAMES,
    SUSPICION_WORDS,
    VERDICT_WORDS,
    fold,
    has_action_advice,
    has_action_claim,
    has_auto_lock_claim,
    has_banned_word,
    has_verdict_claim,
    matched_words,
    strip_accents,
)

__all__ = [
    "ACTION_WORDS",
    "BANNED",
    "CAUSAL_WORDS",
    "CURRENCY_NAMES",
    "NUMBER_RE",
    "SENSITIVE_INPUT_FIELDS",
    "SUSPICION_WORDS",
    "VERDICT_WORDS",
    "Call",
    "claims_match",
    "contains_pii",
    "contains_sensitive_field",
    "find_pii",
    "fold",
    "has_action_advice",
    "has_action_claim",
    "has_auto_lock_claim",
    "has_banned_word",
    "has_verdict_claim",
    "matched_words",
    "number_matches",
    "numbers_come_from_tools",
    "strip_accents",
    "ungrounded_numbers",
]
