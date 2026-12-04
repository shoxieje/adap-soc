"""S-14: policy properties, checked on generated CheckResults (hypothesis).

- any hard_fail never gives GREEN
- any non-pass never activates (activation happens only on a policy GREEN)
- the outcome is a pure function of CheckResults + thresholds.yaml (same input, same
  outcome; the order of the results does not matter)
"""

import random

from hypothesis import given
from hypothesis import strategies as st

from ekyc.contracts.check import CheckResult, CheckStatus
from ekyc.contracts.decision import Decision, RuleHit
from ekyc.policy.engine import DocumentRequest, evaluate
from ekyc.policy.thresholds import load_thresholds

THRESHOLDS = load_thresholds()
CHECKS = sorted(THRESHOLDS.required_checks)  # onboarding checks only
STATUSES: list[CheckStatus] = ["pass", "grey", "fail", "hard_fail", "error"]


def result(check: str, status: CheckStatus, score: float | None = None) -> CheckResult:
    cfg = THRESHOLDS.checks[check]
    return CheckResult(
        check=check,
        score=score,
        direction=cfg.direction,
        threshold=cfg.threshold,
        grey_zone=cfg.grey_zone,
        status=status,
        reasons=[],
        evidence={},
        model_version="test",
        latency_ms=0,
    )


scores = st.none() | st.floats(min_value=0.0, max_value=1.0, allow_nan=False)


@st.composite
def check_results(draw: st.DrawFn) -> list[CheckResult]:
    statuses = draw(st.dictionaries(st.sampled_from(CHECKS), st.sampled_from(STATUSES)))
    return [result(c, s, draw(scores)) for c, s in statuses.items()]


BUDGET = THRESHOLDS.retry_budgets.quality_per_step
retakes = st.integers(min_value=0, max_value=BUDGET + 2)


def activates(outcome: Decision | DocumentRequest) -> bool:
    return isinstance(outcome, Decision) and outcome.outcome == "GREEN"


@given(check_results(), retakes)
def test_any_hard_fail_never_gives_green(results: list[CheckResult], n: int) -> None:
    if any(r.status == "hard_fail" for r in results):
        assert not activates(evaluate("case", results, THRESHOLDS, card_retakes=n))


@given(check_results(), retakes)
def test_any_non_pass_never_activates(results: list[CheckResult], n: int) -> None:
    if any(r.status != "pass" for r in results):
        assert not activates(evaluate("case", results, THRESHOLDS, card_retakes=n))


@given(check_results(), retakes)
def test_green_needs_every_required_check_passed(
    results: list[CheckResult], n: int
) -> None:
    if activates(evaluate("case", results, THRESHOLDS, card_retakes=n)):
        passed = {r.check for r in results if r.status == "pass"}
        assert set(THRESHOLDS.required_checks) <= passed


@given(check_results())
def test_every_amber_or_red_says_why_and_green_has_no_flags(
    results: list[CheckResult],
) -> None:
    d = evaluate("case", results, THRESHOLDS, card_retakes=0)
    if isinstance(d, Decision):
        assert (d.outcome == "GREEN") == (d.flags == [])


@given(check_results(), retakes, st.randoms(use_true_random=False))
def test_outcome_is_a_pure_function_of_the_results(
    results: list[CheckResult], n: int, rnd: random.Random
) -> None:
    first = evaluate("case", results, THRESHOLDS, card_retakes=n)
    shuffled = list(results)
    rnd.shuffle(shuffled)
    assert evaluate("case", shuffled, THRESHOLDS, card_retakes=n) == first
    assert evaluate("case", results, THRESHOLDS, card_retakes=n) == first


@given(check_results())
def test_no_retake_once_the_budget_is_spent(results: list[CheckResult]) -> None:
    """R1b cannot loop: at the quality budget, every input gets a Decision."""
    d = evaluate("case", results, THRESHOLDS, card_retakes=BUDGET)
    assert isinstance(d, Decision)


# Worked examples from architecture §6.


def all_pass() -> dict[str, CheckResult]:
    return {c: result(c, "pass") for c in THRESHOLDS.required_checks}


def outcome_with(**statuses: CheckStatus) -> Decision | DocumentRequest:
    results = all_pass()
    for check, status in statuses.items():
        results[check] = result(check, status)
    return evaluate("case", list(results.values()), THRESHOLDS, card_retakes=0)


def test_r5_all_pass_is_green() -> None:
    d = outcome_with()
    assert (
        isinstance(d, Decision)
        and d.outcome == "GREEN"
        and d.rule_trace[0].rule == "R5"
    )


def test_r1_blacklist_hard_fail_is_red() -> None:
    d = outcome_with(blacklist="hard_fail")
    assert isinstance(d, Decision) and d.outcome == "RED"
    assert [h.rule for h in d.rule_trace] == ["R1"]


def test_r2_face_match_fail_is_red() -> None:
    d = outcome_with(face_match="fail")
    assert isinstance(d, Decision) and d.outcome == "RED"


def test_r2b_deepfake_alone_is_never_red() -> None:
    for status in ("grey", "fail", "hard_fail"):
        d = outcome_with(deepfake=status)
        assert isinstance(d, Decision) and d.outcome == "AMBER"


def test_r1b_low_confidence_ocr_asks_for_a_retake() -> None:
    assert isinstance(outcome_with(cccd_rules="hard_fail", ocr="grey"), DocumentRequest)


def test_r1b_selects_a_deterministic_hint_from_card_quality() -> None:
    results = all_pass()
    results["cccd_rules"] = result("cccd_rules", "hard_fail")
    results["ocr"] = result("ocr", "grey")

    cases: tuple[tuple[CheckStatus, str, str], ...] = (
        ("fail", "GLARE_DETECTED", "lighting"),
        ("fail", "glare", "lighting"),
        ("fail", "NO_GLARE", "frame"),
        ("pass", "GLARE_DETECTED", "frame"),
        ("fail", "CARD_CROPPED", "frame"),
        ("fail", "IMAGE_UNREADABLE", "frame"),
    )
    for status, reason, hint in cases:
        results["quality_gate"] = result("quality_gate", status).model_copy(
            update={"reasons": [reason]}
        )
        retake = evaluate("case", list(results.values()), THRESHOLDS, card_retakes=0)
        assert isinstance(retake, DocumentRequest)
        assert retake.rule_trace[0].inputs["retake_hint"] == hint
        assert retake.retake_hint == hint

    assert (
        DocumentRequest(
            case_id="case", target="doc_upload", rule_trace=[], policy_version="v1"
        ).retake_hint
        is None
    )
    assert (
        DocumentRequest(
            case_id="case",
            target="doc_upload",
            rule_trace=[
                RuleHit(rule="R1", inputs={"retake_hint": "lighting"}, effect="RED")
            ],
            policy_version="v1",
        ).retake_hint
        is None
    )


def test_r1b_does_not_hide_another_red() -> None:
    d = outcome_with(cccd_rules="hard_fail", ocr="grey", blacklist="hard_fail")
    assert isinstance(d, Decision) and d.outcome == "RED"


def unread_card(*, ocr: CheckStatus, card_retakes: int) -> Decision | DocumentRequest:
    results = all_pass()
    results["cccd_rules"] = result("cccd_rules", "error").model_copy(
        update={"reasons": ["UNREADABLE_FIELD"]}
    )
    results["ocr"] = result("ocr", ocr)
    return evaluate(
        "case", list(results.values()), THRESHOLDS, card_retakes=card_retakes
    )


def test_r1b_an_unreadable_card_field_asks_for_a_retake() -> None:
    assert isinstance(unread_card(ocr="pass", card_retakes=0), DocumentRequest)


def test_r1b_an_ocr_outage_goes_to_a_reviewer_not_a_retake() -> None:
    d = unread_card(ocr="error", card_retakes=0)
    assert isinstance(d, Decision) and d.outcome == "AMBER"


def test_r1b_stops_once_the_retake_budget_is_spent() -> None:
    d = unread_card(ocr="pass", card_retakes=BUDGET)
    assert isinstance(d, Decision) and d.outcome == "AMBER"
    results = all_pass()
    results["cccd_rules"] = result("cccd_rules", "hard_fail")
    results["ocr"] = result("ocr", "grey")
    d = evaluate("case", list(results.values()), THRESHOLDS, card_retakes=BUDGET)
    assert isinstance(d, Decision) and d.outcome == "RED"


def test_a_cccd_rules_fail_alone_is_amber() -> None:
    """#3 returns `fail` for an expired card: review, not evidence of fraud."""
    d = outcome_with(cccd_rules="fail")
    assert isinstance(d, Decision) and d.outcome == "AMBER"


def test_r6_missing_required_check_is_not_green() -> None:
    results = [r for c, r in all_pass().items() if c != "liveness"]
    d = evaluate("case", results, THRESHOLDS, card_retakes=0)
    assert isinstance(d, Decision) and d.outcome == "AMBER"
