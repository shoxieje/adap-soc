"""L1 for #12: alerts per 10,000 and recall per pattern, with answers known in advance."""

import numpy as np
import pytest

from ekyc.risk.aml.l1 import evaluate
from ekyc.risk.aml.l1_data import UNPATTERNED
from ekyc.risk.aml.l1_extras import Extras, evaluate_extras

THRESHOLD = 0.5


class World:
    """100 laundering rows then 5,900 legitimate ones, 10 rows per account over 3 days; a
    perfect model, except 40 laundering rows (60-99) that score 0.4. Patterns: rows 0-59
    fan_out, 60-89 cycle, 90-99 unpatterned."""

    def __init__(self) -> None:
        n = 6000
        self.y = np.arange(n) < 100
        self.model = self.y.astype(np.float64)
        self.model[60:100] = 0.4
        self.groups = np.arange(n) // 10
        self.days = np.arange(n) % 3
        self.patterns = np.where(self.y, "fan_out", "").astype(object)
        self.patterns[60:90] = "cycle"
        self.patterns[90:100] = UNPATTERNED

    def run(self, resample_count: int = 40) -> Extras:
        return evaluate_extras(
            self.y,
            self.model,
            self.groups,
            self.days,
            self.patterns.astype(str),
            threshold=THRESHOLD,
            resample_count=resample_count,
        )


def v(r: Extras, name: str) -> float | None:
    return r["numbers"][name]["value"]


def test_an_alert_is_one_account_and_day_not_one_transaction() -> None:
    r = World().run()

    # 60 flagged rows (accounts 0-5, 10 rows over 3 days each): 6 accounts x 3 days
    assert r["c1_alerts"] == 18
    assert v(r, "c1_alerts_per_10k") == pytest.approx(18 / 6000 * 1e4)
    w = World()
    w.days = np.zeros(6000, dtype=int)  # one day: one alert per account
    assert w.run()["c1_alerts"] == 6


def test_flagged_rows_of_one_account_and_day_open_one_alert_between_them() -> None:
    w = World()
    w.model[[100, 103]] = 0.9  # account 10, both on day 1: one new alert
    assert w.run()["c1_alerts"] == 18 + 1
    w.model[101] = 0.9  # account 10, day 2: a second new alert
    assert w.run()["c1_alerts"] == 18 + 2


def test_recall_per_pattern_has_the_unpatterned_bucket() -> None:
    r = World().run()

    assert r["patterns"] == {"cycle": 30, "fan_out": 60, UNPATTERNED: 10}
    assert v(r, "recall_fan_out") == 1.0
    assert v(r, "recall_cycle") == 0.0
    assert v(r, f"recall_{UNPATTERNED}") == 0.0


def test_a_pattern_missing_from_some_resamples_is_left_out_of_those_not_made_null() -> (
    None
):
    w = World()
    w.patterns[90:100] = "rare"  # the 10 rows of one account
    r = w.run(resample_count=200)

    n = r["numbers"]["recall_rare"]
    # that account is absent from about 0.9**10 = 35% of the resamples: no value in those
    assert 0 < n["valid"] < 200
    assert n["lo"] is not None and n["hi"] is not None
    assert n["value"] == 0.0


def test_the_resamples_are_the_ones_of_evaluate_so_the_numbers_are_paired() -> None:
    w = World()
    w.patterns[w.y] = (
        "all"  # one pattern with every laundering row: its recall is c1_recall
    )
    core = evaluate(
        w.y, w.model, np.zeros(6000), w.groups, threshold=THRESHOLD, resample_count=40
    )["numbers"]["c1_recall"]
    mine = w.run()["numbers"]["recall_all"]

    assert mine == core


def test_inputs_are_checked_before_any_resample() -> None:
    w = World()
    with pytest.raises(ValueError, match="days"):
        evaluate_extras(
            w.y,
            w.model,
            w.groups,
            w.days[:-1],
            w.patterns.astype(str),
            threshold=THRESHOLD,
            resample_count=10**9,
        )
    w.patterns[5] = ""  # a laundering row without a pattern name
    with pytest.raises(ValueError, match="pattern"):
        w.run()
    w = World()
    w.model[5] = np.nan
    with pytest.raises(ValueError, match="finite"):
        w.run()
    with pytest.raises(ValueError, match="at least 1"):
        World().run(resample_count=0)


def test_a_missing_sending_account_is_refused() -> None:
    w = World()
    groups = w.groups.astype(object)
    groups[4] = None
    with pytest.raises(ValueError, match="missing sending account"):
        evaluate_extras(
            w.y, w.model, groups, w.days, w.patterns.astype(str), threshold=THRESHOLD
        )


def test_a_pattern_too_thin_for_an_interval_has_none_and_says_on_how_many_it_stands() -> (
    None
):
    w = World()
    w.patterns[90:100] = "rare"
    n = w.run(resample_count=50)["numbers"]["recall_rare"]
    assert n["resamples"] == 50 and n["valid"] < 40
    assert n["lo"] is None and n["hi"] is None and n["value"] == 0.0
