"""The reasons behind a #12 score, as data for the reviewer: code, label, a sentence, the value.

`reasons` reads what an alert already carries (an `AlertExplanation`, or one
`TransactionExplanation`, and the alert's `velocity_rule_hits`) and returns structured reasons.
It computes nothing about money or risk, writes nothing back, and never changes the alert or
its explanation. Every word comes from `labels.py` and the templates below: no model, no LLM.

How a list is built:

- A velocity rule the alert hit (`velocity_rule_hits`) comes first, always: it is the evidence a
  reviewer reads at once. Its SHAP term is attached when the explained transaction has it.
- The other terms are merged by `reason_code` (the columns of one family, both sides included,
  become one reason: SHAP terms add, as SHAP does), ordered by the size of the merged SHAP, and
  the first `k` are kept. A term of exactly 0 says nothing and is left out.
- A merged reason shows the label, value and description of its largest term.
- A column with no label raises `UnknownFeature`, and so does a rule that is not in `RULES`:
  nothing is dropped silently.

An `AlertExplanation` is read through its first item, the highest-scoring transaction (the
order its contract sets).

SHAP explains the model's prediction, not the account: the sentences say how a factor moved the
score ("làm tăng / làm giảm điểm rủi ro của mô hình"), never what an account did or why.
"""

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from ekyc.contracts.alert import (
    AlertExplanation,
    FeatureContribution,
    TransactionExplanation,
)
from ekyc.risk.aml.labels import (
    EFFECT,
    EFFECT_RULE_NO_SHAP,
    LABELS,
    MERGED,
    Direction,
    FeatureLabel,
)
from ekyc.risk.aml.rules import RULES


class UnknownFeature(ValueError):
    """A column the model reports has no entry in `labels.LABELS` (or a rule is unknown)."""


class Reason(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    reason_code: str
    label: str
    text: str  # what the factor measures, then how it moved the score
    # formatted; "kích hoạt" for a rule the alert hit; None for an amount, never printed
    value: str | None
    direction: Direction
    shap: (
        float | None
    )  # sum of the merged SHAP terms (log-odds); None: a rule with no term
    features: tuple[str, ...]  # the model columns merged into this reason
    is_rule: bool  # the reason of a velocity rule (B1)


def _format(label: FeatureLabel, value: float | None, feature: str) -> str | None:
    if label.unit == "money":
        return None  # whatever value came in: an amount is never printed
    if value is None:
        raise UnknownFeature(f"{feature}: no value, and it is not an amount")
    if label.unit == "flag":
        return "có" if value >= 0.5 else "không"
    if label.unit == "share":
        return f"{round(value * 100)}%"
    return (
        str(round(value))
        if abs(value - round(value)) < 1e-9
        else f"{value:g}".replace(".", ",")
    )


def _label(feature: str) -> FeatureLabel:
    try:
        return LABELS[feature]
    except KeyError:
        raise UnknownFeature(
            f"{feature!r} has no label: add it to ekyc/risk/aml/labels.py"
        ) from None


ZERO_SHAP = 1e-6


def _reason(terms: list[FeatureContribution], *, hit: bool = False) -> Reason | None:
    """One reason from the terms (at least one) of one `reason_code`, or None if the group
    cancels below `ZERO_SHAP`. `hit`: the alert's `velocity_rule_hits` has this rule."""
    total = sum(t.shap for t in terms)
    if abs(total) < ZERO_SHAP:
        return None
    direction: Direction = "increase" if total > 0 else "decrease"
    same_sign = [t for t in terms if (t.shap > 0) == (total > 0)]
    main = max(same_sign, key=lambda t: abs(t.shap))
    label = _label(main.feature)
    merged = " " + MERGED.format(n=len(terms)) if len(terms) > 1 else ""
    return Reason(
        reason_code=label.reason_code,
        label=label.label,
        text=f"{label.description}. {EFFECT[direction]}{merged}",
        value="kích hoạt" if hit else _format(label, main.value, main.feature),
        direction=direction,
        shap=round(total, 6),
        features=tuple(t.feature for t in terms),
        is_rule=label.group == "velocity",
    )


def _rule_only(rule: str) -> Reason:
    label = _label(rule)
    return Reason(
        reason_code=label.reason_code,
        label=label.label,
        text=f"{label.description}. {EFFECT_RULE_NO_SHAP}",
        value="kích hoạt",
        direction="increase",
        shap=None,
        features=(rule,),
        is_rule=True,
    )


def reasons(
    explanation: AlertExplanation | TransactionExplanation,
    *,
    velocity_rule_hits: Sequence[str] = (),
    k: int = 5,
) -> list[Reason]:
    """The velocity rules the alert hit, then the `k` largest merged SHAP reasons.

    `k` counts the reasons that are not rules: the rules are at most four and always shown.
    """
    if isinstance(explanation, AlertExplanation):
        if not explanation.items:
            return [_rule_only(r) for r in _checked(velocity_rule_hits)]
        explanation = explanation.items[0]
    hits = _checked(velocity_rule_hits)

    by_code: dict[str, list[FeatureContribution]] = {}
    for term in explanation.contributions:
        label = _label(term.feature)  # raises on a column with no label
        if term.shap != 0:
            by_code.setdefault(label.reason_code, []).append(term)

    rules = []
    for rule in hits:
        terms = by_code.pop(rule, [])
        active = [t for t in terms if t.value is not None and t.value >= 0.5]
        reason = _reason(active, hit=True) if active else None
        rules.append(reason if reason is not None else _rule_only(rule))
    rest = [r for terms in by_code.values() if (r := _reason(terms)) is not None]
    rest.sort(key=lambda r: -abs(r.shap or 0.0))  # stable: ties keep the SHAP order
    return [*rules, *rest[:k]]


def _checked(hits: Sequence[str]) -> list[str]:
    """The rules in `RULES` order, each once; an unknown name raises."""
    unknown = sorted(set(hits) - set(RULES))
    if unknown:
        raise UnknownFeature(f"not a velocity rule: {unknown}")
    return [r for r in RULES if r in hits]
