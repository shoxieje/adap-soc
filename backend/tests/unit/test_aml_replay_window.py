"""#12 replay, the computing half: split by calendar day, score, group flagged transactions
into one alert candidate per sending account and window, explain the highest scores.

No database: the alert row belongs to the service layer. A transaction is flagged by a function
the caller hands in, so this layer holds no copy of T1; the last two tests hand in T1 itself,
the way the service layer will.
Synthetic data only; a small model trained on noise stands in for the served one, since these
tests check grouping, order and explanations, not how well it scores.
"""

import tempfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from ekyc.contracts.alert import (
    AlertExplanation,
    FeatureContribution,
    TransactionExplanation,
)
from ekyc.contracts.check import CheckResult
from ekyc.contracts.thresholds import CheckThreshold, Thresholds
from ekyc.policy.engine import transaction_alert
from ekyc.policy.thresholds import load_thresholds
from ekyc.risk.aml.data import load_hismall
from ekyc.risk.aml.model import MODEL_INPUTS, AmlModel, inputs, save
from ekyc.risk.aml.rules import RULES
from ekyc.risk.aml.train import train
from ekyc.risk.replay.config import C1_CONFIG, C1Config, load_c1, load_model
from ekyc.risk.replay.window import score_window, windows


def _term() -> FeatureContribution:
    return FeatureContribution(feature="from_fan_out", value=7.0, shap=0.25)


def test_an_explanation_is_a_model_version_and_the_terms_of_each_explained_transaction() -> (
    None
):
    item = TransactionExplanation(
        transaction_id="12", score=0.9, contributions=[_term()]
    )
    e = AlertExplanation(model_version="aml-1/r02", items=[item])
    assert e.items[0].contributions[0].feature == "from_fan_out"
    assert e.model_dump()["items"][0]["transaction_id"] == "12"


def test_an_explanation_holds_at_most_ten_transactions_and_nothing_unknown() -> None:
    item = TransactionExplanation(
        transaction_id="1", score=0.9, contributions=[_term()]
    )
    AlertExplanation(model_version="aml-1/r02", items=[item] * 10)
    with pytest.raises(ValidationError):
        AlertExplanation(model_version="aml-1/r02", items=[item] * 11)
    with pytest.raises(ValidationError):
        TransactionExplanation(  # type: ignore[call-arg]
            transaction_id="1", score=0.9, contributions=[], amount="10.00"
        )


FX = {"US Dollar": Decimal("1"), "Euro": Decimal("0.8534")}
HEADER = (
    "Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,"
    "Amount Paid,Payment Currency,Payment Format,Is Laundering"
)
FORMATS = ["ACH", "Bitcoin", "Cash", "Cheque", "Credit Card", "Reinvestment", "Wire"]
CFG = CheckThreshold(direction="higher_is_riskier", threshold=None)


def _frame(days: tuple[int, ...] = (1, 2), per_day: int = 80) -> pd.DataFrame:
    """Synthetic transactions among six accounts, written out of time order."""
    rng = np.random.default_rng(4)
    lines = [HEADER]
    for day in days:
        for _ in range(per_day):
            hour, minute = rng.integers(0, 24), rng.integers(0, 60)
            src, dst = rng.choice(6, 2, replace=False)
            amount = float(np.round(rng.lognormal(6, 1.5), 2))
            fmt = FORMATS[int(rng.integers(0, 7))]
            cur = "Euro" if src % 2 else "US Dollar"
            lines.append(
                f"2022/09/{day:02} {hour:02}:{minute:02},0{src},A{src},0{dst},A{dst},"
                f"{amount},{cur},{amount},{cur},{fmt},0"
            )
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "HI-Small_Trans.csv"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return load_hismall(path)


def _model(root: Path, *, hot: bool = False) -> tuple[AmlModel, str]:
    """A model trained on noise. `hot` makes most labels positive, so it scores high."""
    rng = np.random.default_rng(0)
    x = pd.DataFrame(
        rng.normal(size=(400, len(MODEL_INPUTS))), columns=list(MODEL_INPUTS)
    )
    y = ((rng.random(400) < 0.8) if hot else (x.iloc[:, 0] > 1.0)).astype(int)
    y = np.asarray(y)
    result = train(x[:300], y[:300], x[300:], y[300:], spw=3.0, rounds=10)
    run = root / "aml-1" / "r01"
    sha = save(result.booster, run)
    return AmlModel.load(run, sha), sha


def test_windows_are_calendar_days_in_time_order() -> None:
    found = list(windows(_frame((2, 1))))  # the later day is written first
    assert [(start, end) for start, end, _ in found] == [
        (datetime(2022, 9, 1), datetime(2022, 9, 2)),
        (datetime(2022, 9, 2), datetime(2022, 9, 3)),
    ]
    assert all(len(w) == 80 for _, _, w in found)
    assert all(
        w["at"].is_monotonic_increasing
        and (w["at"] >= start).all()
        and (w["at"] < end).all()
        for start, end, w in found
    )


def test_each_flagged_sender_gets_one_candidate_with_its_flagged_transactions(
    tmp_path: Path,
) -> None:
    model, _ = _model(tmp_path)
    (start, end, day), *_ = windows(_frame())
    scores = pd.Series(model.score(inputs(day, FX)), index=day["txn_id"])
    cut = float(scores.median())
    got = score_window(model, day, FX, is_flagged=lambda s: s >= cut)
    # by hand: the flagged rows of the window, grouped by sending account
    flagged = day[(scores >= cut).to_numpy()]
    assert [c.account_id for c in got] == sorted(set(flagged["from_account"]))
    for c in got:
        mine = flagged[flagged["from_account"] == c.account_id]
        assert (c.window_start, c.window_end) == (start, end)
        assert c.transaction_ids == list(mine["txn_id"])  # in time order
        assert c.counterparty_account_ids == list(dict.fromkeys(mine["to_account"]))
        assert c.score == pytest.approx(float(scores[mine["txn_id"]].max()))
        assert set(c.velocity_rule_hits) <= set(RULES)


def test_explanations_are_the_ten_highest_scores_with_five_terms_each(
    tmp_path: Path,
) -> None:
    model, _ = _model(tmp_path)
    (_, _, day), *_ = windows(_frame())
    got = score_window(model, day, FX, is_flagged=lambda s: True)
    big = max(got, key=lambda c: len(c.transaction_ids))
    assert len(big.transaction_ids) > 10  # the cap bites here
    assert len(big.explanation.items) == 10
    assert big.explanation.model_version == "aml-1/r01"
    x = inputs(day, FX)
    ids = list(day[day["from_account"] == big.account_id]["txn_id"])
    scores = pd.Series(model.score(x.loc[ids]), index=ids)
    want = list(scores.sort_values(ascending=False, kind="stable").index[:10])
    assert [i.transaction_id for i in big.explanation.items] == want
    shown = [i.score for i in big.explanation.items]
    assert shown == sorted(shown, reverse=True)
    for item in big.explanation.items:
        assert len(item.contributions) == 5
        assert (
            item.contributions
            == model.top_contributions(x.loc[[item.transaction_id]], k=5)[0]
        )
    assert big.score == pytest.approx(shown[0])


def test_nothing_flagged_means_no_candidates(tmp_path: Path) -> None:
    model, _ = _model(tmp_path)
    (_, _, day), *_ = windows(_frame())
    assert score_window(model, day, FX, is_flagged=lambda s: False) == []


def test_a_frame_that_spans_two_days_is_not_one_window(tmp_path: Path) -> None:
    model, _ = _model(tmp_path)
    with pytest.raises(ValueError, match="one calendar day"):
        score_window(model, _frame(), FX, is_flagged=lambda s: True)


def test_the_same_window_in_another_row_order_gives_the_same_candidates(
    tmp_path: Path,
) -> None:
    model, _ = _model(tmp_path)
    (_, _, day), *_ = windows(_frame())
    again = day.sample(frac=1, random_state=1).sort_values("at", kind="stable")
    first = score_window(model, day, FX, is_flagged=lambda s: s > 0.2)
    assert first == score_window(model, again, FX, is_flagged=lambda s: s > 0.2)


def test_the_c1_config_pins_run_r02_by_hash() -> None:
    cfg = load_c1(C1_CONFIG)
    assert cfg.run == "aml-1/r02"
    assert len(cfg.model_sha256) == 64 and int(cfg.model_sha256, 16) >= 0
    assert cfg.threshold is not None and 0 < cfg.threshold < 1


def test_a_config_may_leave_the_threshold_empty(tmp_path: Path) -> None:
    path = tmp_path / "c1.yaml"
    path.write_text(f"run: aml-1/r02\nmodel_sha256: {'a' * 64}\nthreshold: null\n")
    assert load_c1(path) == C1Config("aml-1/r02", "a" * 64, None)


def test_the_run_loads_only_as_pinned_else_an_error_result(tmp_path: Path) -> None:
    _, sha = _model(tmp_path)
    ok = load_model(C1Config("aml-1/r01", sha, 0.5), tmp_path, CFG)
    assert isinstance(ok, AmlModel)
    wrong = load_model(C1Config("aml-1/r01", "f" * 64, 0.5), tmp_path, CFG)
    assert not isinstance(wrong, AmlModel)
    assert (wrong.status, wrong.reasons) == ("error", ["MODEL_HASH_MISMATCH"])
    missing = load_model(C1Config("aml-1/r09", sha, 0.5), tmp_path, CFG)
    assert not isinstance(missing, AmlModel)
    assert missing.reasons == ["MODEL_MISSING"]


def _t1_flag(thresholds: Thresholds):  # type: ignore[no-untyped-def]
    """T1 as the service layer will hand it in: a score is flagged when T1 opens an alert."""

    def is_flagged(score: float) -> bool:
        aml = CheckResult(
            check="aml",
            score=score,
            direction="higher_is_riskier",
            threshold=None,
            grey_zone=None,
            status="pass",
            reasons=[],
            evidence={},
            model_version="test",
            latency_ms=0,
        )
        return transaction_alert(aml, thresholds) is not None

    return is_flagged


def test_with_the_shipped_empty_threshold_the_replay_opens_no_alert(
    tmp_path: Path,
) -> None:
    model, _ = _model(tmp_path, hot=True)
    shipped = load_thresholds()
    assert shipped.checks["aml"].threshold is None
    for _, _, day in windows(_frame()):
        scores = model.score(inputs(day, FX))
        assert scores.max() > 0.5  # high scores exist, and still nothing opens
        assert score_window(model, day, FX, is_flagged=_t1_flag(shipped)) == []


def test_with_the_c1_threshold_the_replay_flags_exactly_the_scores_at_or_above_it(
    tmp_path: Path,
) -> None:
    model, _ = _model(tmp_path, hot=True)
    cut = load_c1(C1_CONFIG).threshold
    assert cut is not None
    th = load_thresholds()
    th = th.model_copy(
        update={
            "checks": {
                **th.checks,
                "aml": CheckThreshold(direction="higher_is_riskier", threshold=cut),
            }
        }
    )
    (_, _, day), *_ = windows(_frame())
    scores = pd.Series(model.score(inputs(day, FX)), index=day["txn_id"])
    want = day[(scores >= cut).to_numpy()]
    assert len(want) > 0  # not vacuous
    got = score_window(model, day, FX, is_flagged=_t1_flag(th))
    assert [c.account_id for c in got] == sorted(set(want["from_account"]))
    assert sorted(t for c in got for t in c.transaction_ids) == sorted(want["txn_id"])
    assert all(c.score >= cut for c in got)
