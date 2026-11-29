"""The reviewer note's numbers: short, never scientific notation, never a failing score that
reads equal to its threshold."""

from ekyc.agent.onboarding.explainer import _line, _number
from ekyc.contracts.check import CheckResult


def _result(score: float, threshold: float) -> CheckResult:
    return CheckResult(
        check="face_match",
        score=score,
        direction="higher_is_safer",
        threshold=threshold,
        grey_zone=None,
        status="fail",
        reasons=[],
        evidence={},
        model_version="m",
        latency_ms=1,
    )


def test_numbers_are_short_and_plain() -> None:
    assert _number(0.123456, 4) == "0.1235"
    assert _number(0.5, 4) == "0.5"
    assert _number(0.00001234, 4) == "0"  # not 1.234e-05
    assert _number(12345.0, 4) == "12345"  # not 1.234e+04


def test_a_failing_score_never_reads_equal_to_its_threshold() -> None:
    line = _line(_result(0.29249, 0.2925), {"score": 0.29249, "threshold": 0.2925})
    assert "0.29249" in line and "0.2925" in line
    plain = _line(_result(0.2, 0.2925), {"score": 0.2, "threshold": 0.2925})
    assert "0.2," in plain and "0.2925" in plain
