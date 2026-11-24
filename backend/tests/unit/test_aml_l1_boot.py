"""L1 for #12: the resample and the interval, with answers known in advance."""

from collections.abc import Iterator

import numpy as np
import pytest

from ekyc.eval.metrics import at_threshold, bootstrap_ci, bootstrap_rows
from ekyc.risk.aml.l1_boot import LEVEL, interval, min_valid


def resamples(
    y: np.ndarray, groups: np.ndarray, *, seed: int, n: int
) -> Iterator[np.ndarray]:
    return bootstrap_rows(y, groups, seed=seed, resamples=n)


SEED = 7


def world() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """100 laundering rows then 900 legitimate rows, each account sending 10 rows; the model
    scores 1.0 on 60 laundering rows and 0.9 on 50 legitimate rows, 0.0 on the rest."""
    y = np.r_[np.ones(100, bool), np.zeros(900, bool)]
    score = np.zeros(1000)
    score[:60] = 1.0
    score[100:150] = 0.9
    return y, score, np.arange(1000) // 10


def test_a_resample_is_made_of_whole_accounts_and_keeps_both_classes() -> None:
    y, _, groups = world()

    for rows in resamples(y, groups, seed=SEED, n=20):
        taken = np.bincount(groups[rows], minlength=100)
        assert (taken % 10 == 0).all()  # an account comes in with all of its 10 rows
        assert y[rows].sum() == 100  # 10 laundering accounts drawn out of 10
        assert len(rows) == 1000


def test_the_same_seed_gives_the_same_rows_and_another_seed_other_rows() -> None:
    y, _, groups = world()
    a = [r.tolist() for r in resamples(y, groups, seed=SEED, n=3)]
    b = [r.tolist() for r in resamples(y, groups, seed=SEED, n=3)]
    c = [r.tolist() for r in resamples(y, groups, seed=SEED + 1, n=3)]

    assert a == b and a != c


def test_the_rows_are_the_ones_metrics_bootstrap_ci_draws() -> None:
    y, score, groups = world()
    ci = bootstrap_ci(
        lambda yy, ss: at_threshold(yy, ss, 0.5).recall,
        y,
        score,
        seed=SEED,
        groups=groups,
        resamples=50,
    )
    draws = [
        at_threshold(y[r], score[r], 0.5).recall
        for r in resamples(y, groups, seed=SEED, n=50)
    ]
    mine = interval(ci.point, draws)

    assert mine["lo"] == pytest.approx(ci.lower)
    assert mine["hi"] == pytest.approx(ci.upper)
    assert ci.level == LEVEL and mine["valid"] == 50


def test_resampling_accounts_gives_a_clearly_wider_interval_than_resampling_rows() -> (
    None
):
    y, score, groups = world()

    def width(g: np.ndarray) -> float:
        draws = [
            at_threshold(y[r], score[r], 0.5).recall
            for r in resamples(y, g, seed=SEED, n=300)
        ]
        n = interval(0.6, draws)
        assert n["lo"] is not None and n["hi"] is not None
        return n["hi"] - n["lo"]

    # 10 rows per account: the interval by account is about sqrt(10) times the one by row
    assert width(groups) > 2 * width(np.arange(1000))


def test_when_every_group_holds_a_laundering_row_there_is_nothing_to_resample() -> None:
    y, _, _ = world()

    with pytest.raises(ValueError, match="every group holds a positive row"):
        next(resamples(y, np.zeros(1000, int), seed=SEED, n=1))


def test_draws_need_a_positive_row_and_groups_of_the_right_length() -> None:
    y, _, groups = world()
    with pytest.raises(ValueError, match="no positive rows"):
        next(resamples(np.zeros(1000, bool), groups, seed=SEED, n=1))
    with pytest.raises(ValueError, match="same length"):
        next(resamples(y, groups[:-1], seed=SEED, n=1))


def test_an_interval_leaves_out_the_resamples_where_the_number_is_undefined() -> None:
    draws = [*np.linspace(0.1, 0.4, 40), *[np.nan] * 10]
    n = interval(0.5, draws)

    assert (n["valid"], n["resamples"], n["value"]) == (40, 50, 0.5)
    assert n["lo"] == pytest.approx(np.quantile(np.linspace(0.1, 0.4, 40), 0.025))
    assert n["hi"] == pytest.approx(np.quantile(np.linspace(0.1, 0.4, 40), 0.975))


def test_too_few_defined_resamples_give_no_interval_not_a_point_wide_one() -> None:
    assert min_valid() == 40
    n = interval(0.5, [0.3] + [np.nan] * 999)
    assert (n["value"], n["lo"], n["hi"], n["valid"], n["resamples"]) == (
        0.5,
        None,
        None,
        1,
        1000,
    )


def test_an_infinite_draw_is_an_error_not_left_out() -> None:
    with pytest.raises(ValueError, match="infinite"):
        interval(0.5, [0.1] * 40 + [np.inf])


def test_a_number_that_is_undefined_everywhere_has_no_value_and_no_interval() -> None:
    assert interval(np.nan, [np.nan, np.nan]) == {
        "value": None,
        "lo": None,
        "hi": None,
        "valid": 0,
        "resamples": 2,
    }
