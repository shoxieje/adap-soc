"""Policy rule T1: the AML score (#12) at or above its threshold opens an alert. Nothing locks.

A #12 result that is an error, or whose score is not a finite number, also goes to a reviewer.
"""

import math
from datetime import UTC, datetime

import pytest
import yaml
from pydantic import ValidationError

from ekyc.checks.base import status_from_score
from ekyc.contracts.alert import Alert
from ekyc.contracts.check import CheckResult, CheckStatus
from ekyc.contracts.thresholds import CheckThreshold, Thresholds
from ekyc.policy.engine import t1_flags, transaction_alert
from ekyc.policy.thresholds import load_thresholds
from ekyc.risk.replay.config import load_c1


def _thresholds(aml_threshold: float | None) -> Thresholds:
    th = load_thresholds()
    aml = CheckThreshold(direction="higher_is_riskier", threshold=aml_threshold)
    return th.model_copy(update={"checks": {**th.checks, "aml": aml}})


def _aml(
    score: float | None, status: CheckStatus = "pass", check: str = "aml"
) -> CheckResult:
    return CheckResult(
        check=check,
        score=score,
        direction="higher_is_riskier",
        threshold=None,
        grey_zone=None,
        status=status,
        reasons=[],
        evidence={},
        model_version="test",
        latency_ms=0,
    )


def test_aml_score_at_threshold_opens_an_alert() -> None:
    hit = transaction_alert(_aml(0.8), _thresholds(0.8))
    assert hit is not None
    assert (hit.rule, hit.effect, hit.flag) == ("T1", "alert", None)
    assert hit.inputs == {"aml": 0.8, "threshold": 0.8}


def test_aml_score_below_threshold_opens_nothing() -> None:
    assert transaction_alert(_aml(0.79), _thresholds(0.8)) is None


def test_no_threshold_chosen_yet_opens_nothing() -> None:
    assert transaction_alert(_aml(0.99), _thresholds(None)) is None


def test_the_shipped_thresholds_leave_the_aml_threshold_empty_so_nothing_opens() -> (
    None
):
    shipped = load_thresholds()  # thresholds.yaml as it is: no model_copy
    assert shipped.checks["aml"].threshold is None
    for score in (0.0, 0.5, 0.9999, 1.0):
        assert transaction_alert(_aml(score), shipped) is None


def test_the_c1_threshold_opens_an_alert_at_or_above_it_and_never_locks() -> None:
    c1 = load_c1().threshold
    assert c1 == 0.05291630327701569
    th = _thresholds(c1)
    below = math.nextafter(c1, 0.0)
    assert transaction_alert(_aml(below), th) is None
    for score in (c1, math.nextafter(c1, 1.0), 0.99):
        hit = transaction_alert(_aml(score), th)
        assert hit is not None
        assert (hit.rule, hit.effect, hit.flag) == ("T1", "alert", None)
        assert hit.inputs == {"aml": score, "threshold": c1}
        assert "lock" not in hit.effect.lower()  # only a reviewer locks (D-008)


@pytest.mark.parametrize(
    ("score", "status"),
    [(None, "error"), (float("nan"), "pass"), (float("inf"), "pass")],
)
def test_an_error_or_a_non_finite_score_goes_to_a_reviewer(
    score: float | None, status: CheckStatus
) -> None:
    hit = transaction_alert(_aml(score, status), _thresholds(0.8))
    assert hit is not None
    assert (hit.effect, hit.flag) == ("alert", "CHECK_ERROR")


def test_t1_takes_only_the_aml_result() -> None:
    with pytest.raises(ValueError):
        transaction_alert(_aml(0.9, check="txn_anomaly"), _thresholds(0.8))


def test_an_alert_window_cannot_end_before_it_starts() -> None:
    t0 = datetime(2022, 9, 2, tzinfo=UTC)
    t1 = datetime(2022, 9, 1, tzinfo=UTC)
    with pytest.raises(ValidationError):
        Alert(
            alert_id="a",
            account_id="acc",
            window_start=t0,
            window_end=t1,
            opened_at=t0,
            transaction_ids=["t"],
            score=0.9,
            threshold=0.8,
        )


@pytest.mark.parametrize("value", ["NaN", ".nan", ".inf", "-.inf"])
@pytest.mark.parametrize("key", ["threshold", "hard_threshold"])
def test_a_non_finite_threshold_is_rejected_when_the_file_loads(
    key: str, value: str
) -> None:
    """`score < NaN` is never true: a NaN threshold would alert on every transaction."""
    finite = {"direction": "higher_is_riskier", "threshold": 0.5}
    assert CheckThreshold.model_validate(finite)
    with pytest.raises(ValidationError):
        CheckThreshold.model_validate(finite | yaml.safe_load(f"{key}: {value}"))


def test_t1_is_the_score_to_status_rule_of_every_check() -> None:
    th = _thresholds(0.8)
    for score in (0.0, 0.5, 0.7999, 0.8, 0.95, 1.0):
        expected = status_from_score(score, th.checks["aml"]) != "pass"
        assert t1_flags(score, th) is expected
        assert (transaction_alert(_aml(score), th) is not None) is expected


def test_an_untuned_aml_threshold_flags_nothing() -> None:
    assert t1_flags(1.0, _thresholds(None)) is False


@pytest.mark.parametrize("extra", [{"grey_zone": (0.5, 0.8)}, {"hard_threshold": 0.95}])
def test_aml_takes_one_cut_only(extra: dict[str, object]) -> None:
    th = load_thresholds()
    aml = {"direction": "higher_is_riskier", "threshold": 0.8, **extra}
    with pytest.raises(ValidationError):
        Thresholds.model_validate(
            th.model_dump() | {"checks": {**th.model_dump()["checks"], "aml": aml}}
        )
