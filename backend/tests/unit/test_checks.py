import pytest

from ekyc.checks.base import Check, status_from_score
from ekyc.checks.registry import ONBOARDING_CHECKS
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.policy.thresholds import load_thresholds
from ekyc.risk.graph import GRAPH_FEATURES
from ekyc.risk.txn import TXN_ANOMALY

ALL_CHECKS: list[Check] = [*ONBOARDING_CHECKS.values(), TXN_ANOMALY, GRAPH_FEATURES]


def test_one_check_per_number_1_to_12() -> None:
    assert sorted(c.number for c in ALL_CHECKS) == list(range(1, 13))


def test_every_check_has_thresholds() -> None:
    assert {c.name for c in ALL_CHECKS} == set(load_thresholds().checks)


@pytest.mark.parametrize("check", ALL_CHECKS, ids=lambda c: c.name)
def test_every_check_returns_a_valid_check_result(check: Check) -> None:
    cfg = load_thresholds().checks[check.name]
    res = check.run(CheckInput(subject_id="case-1"), cfg)
    assert isinstance(res, CheckResult)
    assert CheckResult.model_validate(res.model_dump()) == res
    assert res.check == check.name
    assert res.direction == cfg.direction


SAFER = CheckThreshold(direction="higher_is_safer", threshold=0.6, grey_zone=(0.5, 0.6))
RISKIER = CheckThreshold(
    direction="higher_is_riskier",
    threshold=0.5,
    grey_zone=(0.4, 0.5),
    hard_threshold=0.9,
)


@pytest.mark.parametrize(
    ("score", "cfg", "expected"),
    [
        (0.9, SAFER, "pass"),
        (0.6, SAFER, "grey"),  # the grey zone includes its edges
        (0.55, SAFER, "grey"),
        (0.3, SAFER, "fail"),
        (0.1, RISKIER, "pass"),
        (0.45, RISKIER, "grey"),
        (0.7, RISKIER, "fail"),
        (0.9, RISKIER, "hard_fail"),  # forgery score >= hard threshold
    ],
)
def test_status_from_score(score: float, cfg: CheckThreshold, expected: str) -> None:
    assert status_from_score(score, cfg) == expected


def test_status_from_score_needs_a_threshold() -> None:
    with pytest.raises(ValueError):
        status_from_score(
            0.5, CheckThreshold(direction="higher_is_safer", threshold=None)
        )
