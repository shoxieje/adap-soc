"""L1 for #12: the paired numbers of `evaluate`.

Synthetic data only, with answers known in advance: no IBM file, no served model.
"""

import numpy as np
import pytest

from ekyc.eval.metrics import at_threshold, bootstrap_rows, false_alarm_rate_at_recall
from ekyc.risk.aml.l1 import MIN_CAUGHT, Evaluation, evaluate
from ekyc.risk.aml.l1_boot import BOOTSTRAP_SEED

THRESHOLD = 0.5
N = 40  # resamples in most tests


class World:
    """`n_pos` laundering rows then `n_neg` legitimate ones, each account sending 10 rows. A
    perfect model (1.0 on laundering, 0.0 on legitimate); B1 hits one rule on the first
    `b1_pos` laundering rows and the first `b1_neg` legitimate ones."""

    def __init__(
        self, n_pos: int = 100, n_neg: int = 5900, b1_pos: int = 50, b1_neg: int = 590
    ):
        self.y = np.r_[np.ones(n_pos, bool), np.zeros(n_neg, bool)]
        self.model = self.y.astype(np.float64)
        self.rules = np.zeros(n_pos + n_neg)
        self.rules[:b1_pos] = 1.0
        self.rules[n_pos : n_pos + b1_neg] = 1.0
        self.groups = np.arange(n_pos + n_neg) // 10

    def run(self, resample_count: int = N) -> Evaluation:
        return evaluate(
            self.y,
            self.model,
            self.rules,
            self.groups,
            threshold=THRESHOLD,
            resample_count=resample_count,
        )


def imperfect(b1_pos: int = 80) -> World:
    """60 laundering rows score 1.0, 40 score 0.4 (under the threshold); 100 legitimate rows
    score 0.9."""
    w = World(b1_pos=b1_pos)
    w.model[60:100] = 0.4
    w.model[100:200] = 0.9
    return w


def v(r: Evaluation, name: str) -> float | None:
    return r["numbers"][name]["value"]


def test_a_perfect_model_gets_the_perfect_numbers() -> None:
    r = World().run()

    assert v(r, "average_precision") == 1.0
    assert (v(r, "c1_recall"), v(r, "c1_far"), v(r, "c1_precision")) == (1.0, 0.0, 1.0)
    assert v(r, "c1_f1") == 1.0
    assert v(r, "c1_flagged_per_10k_txns") == pytest.approx(100 / 6000 * 1e4)
    assert v(r, "recall_at_far_0.001") == 1.0 and v(r, "recall_at_far_0.01") == 1.0
    assert v(r, "far_at_recall_80") == 0.0
    assert r["counts"]["c1_flagged"] == 100


def test_an_imperfect_model_has_a_false_alarm_rate_and_finite_ratios() -> None:
    r = imperfect().run()

    assert v(r, "c1_recall") == pytest.approx(0.6)
    assert v(r, "c1_far") == pytest.approx(100 / 5900)
    assert v(r, "c1_precision") == pytest.approx(60 / 160)
    assert v(r, "c1_f1") == pytest.approx(
        2 * 60 / (160 + 100)
    )  # 2tp / (flagged + positives)
    assert v(r, "average_precision") == pytest.approx(0.6 + 0.4 * 0.5)
    # recall 80% needs the 0.4 rows, and with them the 100 legitimate rows scored 0.9
    assert v(r, "far_at_recall_80") == pytest.approx(100 / 5900)
    # B1 catches 80 of 100: the model's threshold sits at 0.4, FAR 100/5900 against B1's 590/5900
    assert v(r, "model_far_at_b1_k1_recall") == pytest.approx(100 / 5900)
    assert v(r, "far_gap_k1") == pytest.approx(490 / 5900)
    assert v(r, "far_ratio_k1") == pytest.approx(5.9)


def test_b1_that_catches_half_is_compared_at_exactly_half() -> None:
    r = World().run()

    assert v(r, "b1_k1_recall") == 0.5
    assert v(r, "b1_k1_far") == pytest.approx(590 / 5900)
    assert v(r, "b1_k1_precision") == pytest.approx(50 / 640)
    assert r["counts"]["b1"]["caught"] == {"k1": 50, "k2": 0, "k3": 0, "k4": 0}
    assert r["counts"]["b1"]["flagged"]["k1"] == 640
    assert (
        v(r, "b1_rank_far_at_recall_80") == 1.0
    )  # recall 80% only by flagging every row
    assert (
        v(r, "model_far_at_b1_k1_recall") == 0.0
    )  # a perfect model flags no legitimate row
    assert v(r, "far_ratio_k1") is None  # B1's FAR over a zero FAR: no ratio
    assert r["numbers"]["far_ratio_k1"]["valid"] == 0
    assert r["compared_b1_points"] == {"k1": True, "k2": False}  # k2 catches 0 rows
    assert v(r, "model_far_at_b1_k2_recall") is None  # recall 0: nothing to match


def test_b1_points_two_to_four_count_the_rows_that_hit_that_many_rules() -> None:
    w = World()
    w.rules[:] = 0.0
    w.rules[:32] = (
        4  # laundering rows: 32 hit four rules, 3 hit three, 5 hit two, 10 hit one
    )
    w.rules[32:35] = 3
    w.rules[35:40] = 2
    w.rules[40:50] = 1
    w.rules[100:190] = 1  # legitimate rows: 90 hit one rule, 10 hit two
    w.rules[190:200] = 2
    r = w.run()

    assert r["counts"]["b1"]["caught"] == {"k1": 50, "k2": 40, "k3": 35, "k4": 32}
    assert r["counts"]["b1"]["flagged"] == {"k1": 150, "k2": 50, "k3": 35, "k4": 32}
    assert [v(r, f"b1_k{k}_recall") for k in (1, 2, 3, 4)] == [0.5, 0.4, 0.35, 0.32]
    assert v(r, "b1_k2_far") == pytest.approx(10 / 5900)
    assert v(r, "b1_k3_far") == 0.0
    assert v(r, "far_gap_k2") == pytest.approx(
        10 / 5900
    )  # the model's FAR at recall 0.4 is 0
    assert r["compared_b1_points"] == {"k1": True, "k2": True}


def test_a_b1_point_that_catches_too_few_rows_is_not_compared() -> None:
    assert World(b1_pos=MIN_CAUGHT - 1).run()["compared_b1_points"]["k1"] is False
    assert World(b1_pos=MIN_CAUGHT).run()["compared_b1_points"]["k1"] is True


def test_precision_with_nothing_flagged_has_no_value_and_says_so() -> None:
    w = World()
    w.model[:] = 0.0  # no row reaches the threshold
    r = w.run()

    assert r["numbers"]["c1_precision"] == {
        "value": None,
        "lo": None,
        "hi": None,
        "valid": 0,
        "resamples": N,
    }
    assert v(r, "c1_f1") == 0.0 and v(r, "c1_recall") == 0.0


def test_a_difference_is_taken_inside_each_resample_not_between_two_intervals() -> None:
    w = imperfect()
    gaps = []
    for rows in bootstrap_rows(w.y, w.groups, seed=BOOTSTRAP_SEED, resamples=N):
        y, m, r = w.y[rows], w.model[rows], w.rules[rows]
        b1 = at_threshold(y, r, 1)
        model_far = false_alarm_rate_at_recall(y, m, b1.recall).false_alarm_rate
        gaps.append(b1.false_alarm_rate - model_far)
    lo, hi = np.quantile(gaps, [0.025, 0.975])

    n = w.run()["numbers"]["far_gap_k1"]

    assert n["lo"] == pytest.approx(lo) and n["hi"] == pytest.approx(hi)
    assert n["valid"] == N


def test_every_number_has_an_interval_and_the_run_is_repeatable() -> None:
    a, b = imperfect().run(), imperfect().run()

    assert a == b  # one seed, one answer
    for name, n in a["numbers"].items():
        if n["lo"] is not None and n["hi"] is not None and n["value"] is not None:
            assert n["lo"] - 1e-12 <= n["value"] <= n["hi"] + 1e-12, name
    b1 = a["numbers"]["b1_k1_recall"]
    assert b1["lo"] is not None and b1["hi"] is not None
    assert b1["lo"] < 0.8 < b1["hi"]
    assert a["counts"]["groups"] == 600


@pytest.mark.parametrize("bad", [-1, 2, 0.5])
def test_a_label_that_is_not_zero_or_one_is_refused(bad: float) -> None:
    w = World()
    y = w.y.astype(float)
    y[3] = bad

    with pytest.raises(ValueError, match="0/1"):
        evaluate(y, w.model, w.rules, w.groups, threshold=THRESHOLD)


def test_a_wrong_length_is_refused_before_any_resample_is_drawn() -> None:
    w = World()

    with pytest.raises(ValueError, match="groups"):
        evaluate(
            w.y,
            w.model,
            w.rules,
            w.groups[:-1],
            threshold=THRESHOLD,
            resample_count=10**9,  # would not return if it started
        )


def test_scores_and_classes_must_be_usable() -> None:
    w = World()
    w.model[5] = np.nan
    with pytest.raises(ValueError, match="model_score must be finite"):
        w.run()
    w = World()
    w.y[:] = False
    with pytest.raises(ValueError, match="both"):
        w.run()
    with pytest.raises(ValueError, match="at least 1"):
        World().run(resample_count=0)


@pytest.mark.parametrize("bad", [np.nan, -3.0, 5.0, 1.5])
def test_rules_hit_outside_zero_to_four_rules_is_refused(bad: float) -> None:
    w = World()
    w.rules[7] = bad
    with pytest.raises(ValueError, match="rules_hit"):
        w.run(resample_count=10**9)  # would not return if it started


def test_a_missing_sending_account_is_refused() -> None:
    w = World()
    groups = w.groups.astype(float)
    groups[3] = np.nan
    with pytest.raises(ValueError, match="missing sending account"):
        evaluate(w.y, w.model, w.rules, groups, threshold=THRESHOLD)


def test_with_tied_scores_the_model_point_reports_the_recall_it_reaches() -> None:
    """B1 catches 40 of 100; the model ties 50 laundering and 200 legitimate rows at 1.0, so
    its first point reaching recall 0.4 flags all of them: recall 0.5, not 0.4."""
    w = World(b1_pos=40, b1_neg=10)
    w.model[:] = 0.0
    w.model[:50] = 1.0
    w.model[100:300] = 1.0
    r = w.run()
    assert v(r, "b1_k1_recall") == pytest.approx(0.4)
    assert v(r, "model_recall_at_b1_k1_recall") == pytest.approx(0.5)
    assert v(r, "model_far_at_b1_k1_recall") == pytest.approx(200 / 5900)
