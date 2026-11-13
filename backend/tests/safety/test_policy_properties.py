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
from ekyc.contracts.decision import Decision
from ekyc.policy.engine import RetakeRequest, evaluate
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


def activates(outcome: Decision | RetakeRequest) -> bool:
    return isinstance(outcome, Decision) and outcome.outcome == "GREEN"


@given(check_results())
def test_any_hard_fail_never_gives_green(results: list[CheckResult]) -> None:
    if any(r.status == "hard_fail" for r in results):
        assert not activates(evaluate("case", results, THRESHOLDS))


@given(check_results())
def test_any_non_pass_never_activates(results: list[CheckResult]) -> None:
    if any(r.status != "pass" for r in results):
        assert not activates(evaluate("case", results, THRESHOLDS))


@given(check_results())
def test_green_needs_every_required_check_passed(results: list[CheckResult]) -> None:
    if activates(evaluate("case", results, THRESHOLDS)):
        passed = {r.check for r in results if r.status == "pass"}
        assert set(THRESHOLDS.required_checks) <= passed


@given(check_results())
def test_every_amber_or_red_says_why_and_green_has_no_flags(
    results: list[CheckResult],
) -> None:
    d = evaluate("case", results, THRESHOLDS)
    if isinstance(d, Decision):
        assert (d.outcome == "GREEN") == (d.flags == [])


@given(check_results(), st.randoms(use_true_random=False))
def test_outcome_is_a_pure_function_of_the_results(
    results: list[CheckResult], rnd: random.Random
) -> None:
    first = evaluate("case", results, THRESHOLDS)
    shuffled = list(results)
    rnd.shuffle(shuffled)
    assert evaluate("case", shuffled, THRESHOLDS) == first
    assert evaluate("case", results, THRESHOLDS) == first


# Worked examples from architecture §6.


def all_pass() -> dict[str, CheckResult]:
    return {c: result(c, "pass") for c in THRESHOLDS.required_checks}


def outcome_with(**statuses: CheckStatus) -> Decision | RetakeRequest:
    results = all_pass()
    for check, status in statuses.items():
        results[check] = result(check, status)
    return evaluate("case", list(results.values()), THRESHOLDS)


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
    assert isinstance(outcome_with(cccd_rules="hard_fail", ocr="grey"), RetakeRequest)


def test_r1b_does_not_hide_another_red() -> None:
    d = outcome_with(cccd_rules="hard_fail", ocr="grey", blacklist="hard_fail")
    assert isinstance(d, Decision) and d.outcome == "RED"


def test_r6_missing_required_check_is_not_green() -> None:
    results = [r for c, r in all_pass().items() if c != "liveness"]
    d = evaluate("case", results, THRESHOLDS)
    assert isinstance(d, Decision) and d.outcome == "AMBER"
