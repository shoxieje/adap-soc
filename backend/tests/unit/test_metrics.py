"""The shared L1 harness (eval-plan §1.1, §2): operating points and bootstrap intervals.

A row is flagged as `status_from_score` fails it: score >= threshold for `higher_is_riskier`
(#11, #12), score < threshold for `higher_is_safer` (face match, liveness). The false-alarm
rate is flagged legitimate / legitimate (eval-plan §3.2).

The worked example: 10 transactions, 2 laundering (scores 0.9 and 0.6), 8 legitimate
(0.95, 0.7, 0.5, 0.4, 0.3, 0.2, 0.1, 0.05). Expected values are counted by hand.
"""

from typing import Any

import numpy as np
import numpy.typing as npt
import pytest

from ekyc.contracts.check import Direction
from ekyc.eval.metrics import (
    at_threshold,
    bootstrap_ci,
    false_alarm_rate_at_recall,
    recall_at_false_alarm_rate,
)

Y_TRUE = [1, 1, 0, 0, 0, 0, 0, 0, 0, 0]
SCORE = [0.9, 0.6, 0.95, 0.7, 0.5, 0.4, 0.3, 0.2, 0.1, 0.05]


def test_false_alarm_rate_at_full_recall() -> None:
    # catching both laundering rows needs threshold 0.6; that also flags 0.95 and 0.7: 2 of 8
    op = false_alarm_rate_at_recall(Y_TRUE, SCORE, recall=1.0)
    assert op.threshold == 0.6
    assert op.recall == 1.0
    assert op.false_alarm_rate == 0.25
    assert op.precision == 0.5


def test_false_alarm_rate_at_half_recall() -> None:
    # one laundering row is enough: threshold 0.9 flags it and the 0.95 legitimate row: 1 of 8
    op = false_alarm_rate_at_recall(Y_TRUE, SCORE, recall=0.5)
    assert (op.threshold, op.recall, op.false_alarm_rate) == (0.9, 0.5, 0.125)


def test_recall_at_a_false_alarm_budget() -> None:
    # one false alarm in 8 is allowed: threshold 0.9 spends it on the 0.95 row and catches 1 of 2
    op = recall_at_false_alarm_rate(Y_TRUE, SCORE, false_alarm_rate=0.125)
    assert (op.threshold, op.recall, op.false_alarm_rate) == (0.9, 0.5, 0.125)
    # two in 8: threshold 0.6 flags 0.95 and 0.7 and catches both; 0.5 would flag a third
    op = recall_at_false_alarm_rate(Y_TRUE, SCORE, false_alarm_rate=0.25)
    assert (op.threshold, op.recall, op.false_alarm_rate) == (0.6, 1.0, 0.25)


def test_no_false_alarm_budget_flags_nothing_here() -> None:
    # the top score is a legitimate row, so any flag is a false alarm
    op = recall_at_false_alarm_rate(Y_TRUE, SCORE, false_alarm_rate=0.0)
    assert (op.flagged, op.recall, op.precision) == (0, 0.0, None)


def test_at_threshold_counts_by_hand() -> None:
    op = at_threshold(Y_TRUE, SCORE, 0.5)
    assert (op.flagged, op.positives, op.negatives) == (5, 2, 8)
    assert (op.recall, op.false_alarm_rate, op.precision) == (1.0, 0.375, 0.4)


@pytest.mark.parametrize("y_true", [[0, 0, 0], [1, 1, 1]])
def test_a_set_without_both_classes_is_an_error(y_true: list[int]) -> None:
    with pytest.raises(ValueError):
        at_threshold(y_true, [0.1, 0.2, 0.3], 0.2)


def test_bootstrap_defaults_are_the_eval_plan_ones() -> None:
    ci = bootstrap_ci(
        lambda y, s: at_threshold(y, s, 0.6).recall, Y_TRUE, SCORE, seed=0
    )
    assert (ci.level, ci.resamples) == (0.95, 1000)


def test_bootstrap_of_a_metric_that_cannot_move_collapses_to_the_point() -> None:
    # both laundering rows score >= 0.6, so every resample of the laundering rows is caught
    ci = bootstrap_ci(
        lambda y, s: at_threshold(y, s, 0.6).recall, Y_TRUE, SCORE, seed=0
    )
    assert (ci.point, ci.lower, ci.upper) == (1.0, 1.0, 1.0)


def test_bootstrap_interval_brackets_the_point_and_repeats_with_the_seed() -> None:
    def far(y: npt.NDArray[np.bool_], s: npt.NDArray[np.float64]) -> float:
        return at_threshold(y, s, 0.6).false_alarm_rate

    ci = bootstrap_ci(far, Y_TRUE, SCORE, seed=7)
    assert ci.point == 0.25
    assert 0.0 <= ci.lower <= ci.point <= ci.upper <= 1.0
    assert ci.lower < ci.upper  # 2 of 8 legitimate rows: resampling moves it
    assert bootstrap_ci(far, Y_TRUE, SCORE, seed=7) == ci
    assert bootstrap_ci(far, Y_TRUE, SCORE, seed=8) != ci


def test_an_exact_recall_target_is_not_overshot_by_float_rounding() -> None:
    # 0.55 * 100 is 55.00000000000001 in binary float; 55 of 100 positives is exactly 0.55
    y = [1] * 100 + [0]
    s = [*range(200, 100, -1), 0]
    assert false_alarm_rate_at_recall(y, s, recall=0.55).recall == 0.55


def test_an_exact_false_alarm_budget_is_not_undershot_by_float_rounding() -> None:
    # 0.29 * 100 is 28.999999999999996 in binary float; the budget allows 29 of 100
    y = [0] * 100 + [1]
    s = [*range(100, 0, -1), 0]
    op = recall_at_false_alarm_rate(y, s, false_alarm_rate=0.29)
    assert op.false_alarm_rate == 0.29


@pytest.mark.parametrize(
    ("y_true", "score"),
    [
        ([1, 0, 0], [0.9, float("nan"), 0.1]),  # a NaN score
        ([1, 0, 0], [0.9, float("inf"), 0.1]),  # an infinite score
        ([1, 0, 2], [0.9, 0.5, 0.1]),  # a label that is not 0/1
        (["1", "0", "1", "0"], [0.9, 0.5, 0.4, 0.1]),  # string labels from a CSV
    ],
)
def test_malformed_input_is_an_error(
    y_true: list[int] | list[str], score: list[float]
) -> None:
    with pytest.raises(ValueError):
        at_threshold(y_true, score, 0.5)


# The worked example mirrored for a higher_is_safer score (face match, liveness): s -> 1 - s.
SAFE_SCORE = [round(1 - x, 2) for x in SCORE]


def test_higher_is_safer_flags_below_the_threshold_like_production() -> None:
    # status_from_score passes a higher_is_safer score at the threshold itself: 0.4 is not flagged, 0.1, 0.05 and 0.3 are
    op = at_threshold(Y_TRUE, SAFE_SCORE, 0.4, direction="higher_is_safer")
    assert (op.flagged, op.recall, op.false_alarm_rate) == (3, 0.5, 0.25)


def test_higher_is_safer_operating_points_mirror_the_riskier_ones() -> None:
    op = false_alarm_rate_at_recall(
        Y_TRUE, SAFE_SCORE, 1.0, direction="higher_is_safer"
    )
    assert (op.recall, op.false_alarm_rate) == (1.0, 0.25)
    # flags < just above 0.4: the 0.4 laundering row, not the 0.5 legitimate one
    assert op.threshold == np.nextafter(0.4, np.inf)
    op = recall_at_false_alarm_rate(
        Y_TRUE, SAFE_SCORE, 0.125, direction="higher_is_safer"
    )
    assert (op.threshold, op.recall, op.false_alarm_rate) == (0.3, 0.5, 0.125)


def test_bootstrap_needs_at_least_one_resample() -> None:
    with pytest.raises(ValueError):
        bootstrap_ci(
            lambda y, s: at_threshold(y, s, 0.6).recall,
            Y_TRUE,
            SCORE,
            seed=0,
            resamples=0,
        )


@pytest.mark.parametrize("n", [3, 6, 7, 49, 100])
def test_a_rate_computed_as_k_over_n_round_trips(n: int) -> None:
    # a rate fed back from another operating point (k/n) means exactly k rows
    for k in range(1, n):
        y = [1] * n + [0] * n
        s = [*range(2 * n, n, -1), *range(n, 0, -1)]
        assert false_alarm_rate_at_recall(y, s, k / n).recall == k / n
        assert recall_at_false_alarm_rate(y, s, k / n).false_alarm_rate == k / n


def test_an_unknown_direction_is_refused_not_read_as_safer() -> None:
    y, s = [0, 1], [0.1, 0.9]
    typo: Any = "higher_is_risky"
    with pytest.raises(ValueError, match="direction"):
        at_threshold(y, s, 0.5, typo)
    with pytest.raises(ValueError, match="direction"):
        false_alarm_rate_at_recall(y, s, 0.9, typo)
    with pytest.raises(ValueError, match="direction"):
        recall_at_false_alarm_rate(y, s, 0.1, typo)


def test_a_nan_threshold_is_refused() -> None:
    with pytest.raises(ValueError, match="NaN"):
        at_threshold([0, 1], [0.1, 0.9], float("nan"))


def test_a_recall_too_small_for_one_positive_still_needs_one_catch() -> None:
    directions: tuple[Direction, ...] = ("higher_is_riskier", "higher_is_safer")
    for direction in directions:
        point = false_alarm_rate_at_recall([0, 1, 1], [0.5, 0.1, 0.9], 1e-12, direction)
        assert (point.flagged, point.recall) == (1, 0.5)


def _far(y: npt.NDArray[np.bool_], s: npt.NDArray[np.float64]) -> float:
    return at_threshold(y, s, 0.6).false_alarm_rate


def test_one_row_per_group_is_the_plain_bootstrap() -> None:
    plain = bootstrap_ci(_far, Y_TRUE, SCORE, seed=3)
    assert bootstrap_ci(_far, Y_TRUE, SCORE, seed=3, groups=list("abcdefghij")) == plain


def test_rows_that_move_together_widen_the_interval() -> None:
    """One account's transactions are not independent: resampling rows hides that."""
    # 4 legitimate accounts of 10 transactions each; one account is flagged on every row
    y = [1, 1] + [0] * 40
    score = [0.9, 0.9] + [0.8] * 10 + [0.1] * 30
    account = ["p1", "p2"] + [f"a{i // 10}" for i in range(40)]
    rows = bootstrap_ci(_far, y, score, seed=0)
    accounts = bootstrap_ci(_far, y, score, seed=0, groups=account)
    assert rows.point == accounts.point == 0.25
    assert accounts.upper - accounts.lower > rows.upper - rows.lower


def test_groups_must_match_the_rows_and_leave_a_legitimate_only_group() -> None:
    with pytest.raises(ValueError):
        bootstrap_ci(_far, Y_TRUE, SCORE, seed=0, groups=["a"] * 9)
    with pytest.raises(ValueError):
        bootstrap_ci(
            _far, [1, 0, 1, 0], [0.9, 0.1, 0.8, 0.2], seed=0, groups=[1, 1, 2, 2]
        )
