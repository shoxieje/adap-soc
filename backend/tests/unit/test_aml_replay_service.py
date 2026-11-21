"""The replay's service half: windows -> #12 scores -> T1 -> one stored alert per sending account
and window, idempotent on `(account_id, window_start)`; a scored replay replaces a CHECK_ERROR
alert. Nothing here locks an account.

Synthetic data only; the model is the small one the window tests train (`hot`: most labels
positive, so its scores reach the C1 threshold).
"""

from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from ekyc.contracts.alert import Alert, AlertExplanation
from ekyc.contracts.check import CheckResult
from ekyc.policy.thresholds import load_thresholds
from ekyc.risk.aml.model import inputs
from ekyc.risk.replay.config import C1_CONFIG, C1Config, load_c1, load_model
from ekyc.risk.replay.window import windows
from ekyc.service import c1_thresholds, replay_aml_windows
from tests.unit.test_aml_replay_window import CFG, FX, _frame, _model


class InMemoryAlertStore:
    """An `AlertStore`: one alert per `(account_id, window_start)`; a scored alert replaces a
    CHECK_ERROR one with no case open, nothing else replaces a stored alert."""

    def __init__(self) -> None:
        self.alerts: dict[tuple[str, datetime], Alert] = {}
        self.explanations: dict[str, AlertExplanation] = {}

    def open(self, alert: Alert, explanation: AlertExplanation | None) -> bool:
        key = (alert.account_id, alert.window_start)
        stored = self.alerts.get(key)
        if stored is not None and (
            stored.score is not None
            or stored.case_id is not None
            or alert.score is None
        ):
            return False
        self.alerts[key] = alert
        if explanation is not None:
            assert alert.explanation_ref is not None
            self.explanations[alert.explanation_ref] = explanation
        return True


def _c1() -> C1Config:
    cfg = load_c1(C1_CONFIG)
    assert cfg.threshold == 0.5829714536666871
    return cfg


def test_the_c1_threshold_turns_flagged_transactions_into_one_alert_per_sender_and_window(
    tmp_path: Path,
) -> None:
    model, _ = _model(tmp_path, hot=True)
    cut = _c1().threshold
    assert cut is not None
    th = c1_thresholds(load_thresholds(), _c1())
    store = InMemoryAlertStore()
    frame = _frame()

    opened = replay_aml_windows(frame, model=model, thresholds=th, fx=FX, store=store)

    assert opened == list(store.alerts.values())
    assert len(opened) > 0
    for start, end, day in windows(frame):
        scores = pd.Series(model.score(inputs(day, FX)), index=day["txn_id"])
        flagged = day[(scores >= cut).to_numpy()]  # by hand: score >= threshold
        mine = [a for a in opened if a.window_start == start]
        assert sorted(a.account_id for a in mine) == sorted(
            set(flagged["from_account"])
        )
        for a in mine:
            rows = flagged[flagged["from_account"] == a.account_id]
            assert (a.window_end, a.opened_at) == (end, end)
            assert a.transaction_ids == list(rows["txn_id"])
            assert a.counterparty_account_ids == list(dict.fromkeys(rows["to_account"]))
            assert a.score == pytest.approx(float(scores[rows["txn_id"]].max()))
            assert a.threshold == cut
            assert (
                "/" not in a.alert_id
            )  # "<bank>/<account>" never splits a route or a ref
            assert (a.flag, a.error_reasons) == (None, [])
            assert (
                a.case_id is None
            )  # an alert opens a HITL case later; nothing locks (D-008)
            assert a.explanation_ref is not None
            explanation = store.explanations[a.explanation_ref]
            assert explanation.model_version == "aml-1/r01"
            for item in explanation.items:
                for term in item.contributions:
                    if term.feature.endswith("_usd_equiv"):
                        assert (
                            term.value is None
                        )  # an amount in US Dollars is never quoted


def test_the_shipped_empty_threshold_opens_no_alert(tmp_path: Path) -> None:
    model, _ = _model(tmp_path, hot=True)
    th = load_thresholds()
    assert th.checks["aml"].threshold is None
    store = InMemoryAlertStore()

    opened = replay_aml_windows(
        _frame(), model=model, thresholds=th, fx=FX, store=store
    )

    assert opened == []
    assert store.alerts == {}


def test_replaying_a_window_again_adds_no_second_alert(tmp_path: Path) -> None:
    model, _ = _model(tmp_path, hot=True)
    th = c1_thresholds(load_thresholds(), _c1())
    store = InMemoryAlertStore()
    frame = _frame()

    first = replay_aml_windows(frame, model=model, thresholds=th, fx=FX, store=store)
    before = dict(store.alerts)
    again = replay_aml_windows(frame, model=model, thresholds=th, fx=FX, store=store)

    assert len(first) > 0
    assert again == []  # nothing newly opened
    assert store.alerts == before
    assert len({(a.account_id, a.window_start) for a in first}) == len(first)


def test_a_day_replayed_alone_adds_only_its_own_alerts(tmp_path: Path) -> None:
    model, _ = _model(tmp_path, hot=True)
    th = c1_thresholds(load_thresholds(), _c1())
    store = InMemoryAlertStore()
    frame = _frame()
    day_one = frame[frame["at"] < datetime(2022, 9, 2)]

    replay_aml_windows(day_one, model=model, thresholds=th, fx=FX, store=store)
    n = len(store.alerts)
    replay_aml_windows(frame, model=model, thresholds=th, fx=FX, store=store)

    assert 0 < n < len(store.alerts)
    assert {a.window_start for a in list(store.alerts.values())[:n]} == {
        datetime(2022, 9, 1)
    }


@pytest.mark.parametrize(
    ("cfg", "reason"),
    [
        (C1Config("aml-1/r09", "a" * 64, 0.5), "MODEL_MISSING"),
        (None, "MODEL_HASH_MISMATCH"),
    ],
)
def test_an_unavailable_model_opens_a_check_error_alert_for_every_sender(
    tmp_path: Path, cfg: C1Config | None, reason: str
) -> None:
    _, sha = _model(tmp_path)
    cfg = cfg or C1Config("aml-1/r01", "f" * 64, 0.5)
    model = load_model(cfg, tmp_path, CFG)
    assert isinstance(model, CheckResult) and model.status == "error"
    assert model.reasons == [reason]
    th = c1_thresholds(load_thresholds(), _c1())
    store = InMemoryAlertStore()
    frame = _frame()

    opened = replay_aml_windows(frame, model=model, thresholds=th, fx=FX, store=store)

    for start, _, day in windows(frame):
        mine = {a.account_id: a for a in opened if a.window_start == start}
        assert sorted(mine) == sorted(set(day["from_account"]))  # none dropped
        for account, a in mine.items():
            sent = day[day["from_account"] == account]
            assert a.transaction_ids == list(sent["txn_id"])
            assert a.score is None  # #12 errored: no score (Alert.score)
            assert (a.flag, a.error_reasons) == ("CHECK_ERROR", [reason])
            assert a.explanation_ref is None
            assert a.velocity_rule_hits == []
            assert a.case_id is None
    assert store.explanations == {}


def test_an_unavailable_model_is_an_alert_even_with_the_threshold_empty(
    tmp_path: Path,
) -> None:
    model = load_model(C1Config("aml-1/r09", "a" * 64, None), tmp_path, CFG)
    assert isinstance(model, CheckResult)
    store = InMemoryAlertStore()

    opened = replay_aml_windows(
        _frame(), model=model, thresholds=load_thresholds(), fx=FX, store=store
    )

    assert len(opened) > 0
    assert {a.threshold for a in opened} == {None}


def test_replaying_with_the_model_back_replaces_the_check_error_alerts(
    tmp_path: Path,
) -> None:
    model, _ = _model(tmp_path, hot=True)
    missing = load_model(C1Config("aml-1/r09", "a" * 64, 0.5), tmp_path, CFG)
    th = c1_thresholds(load_thresholds(), _c1())
    store = InMemoryAlertStore()
    frame = _frame()
    day_one = frame[frame["at"] < datetime(2022, 9, 2)]

    errors = replay_aml_windows(frame, model=missing, thresholds=th, fx=FX, store=store)
    twice = replay_aml_windows(frame, model=missing, thresholds=th, fx=FX, store=store)
    # the model is back and only 1 Sep is replayed: the later days keep their CHECK_ERROR
    scored = replay_aml_windows(day_one, model=model, thresholds=th, fx=FX, store=store)
    again = replay_aml_windows(frame, model=missing, thresholds=th, fx=FX, store=store)

    assert twice == [] and again == []  # a CHECK_ERROR never replaces anything
    assert len(scored) > 0
    by_key = {(a.account_id, a.window_start): a for a in scored}
    ids = {(a.account_id, a.window_start): a.alert_id for a in errors}
    kept = 0
    for key, a in store.alerts.items():
        assert a.alert_id == ids[key]  # replaced under the same id
        if key in by_key:
            assert a == by_key[key] and a.explanation_ref in store.explanations
        else:  # not scored again: the CHECK_ERROR stays for a reviewer
            assert (a.flag, a.score) == ("CHECK_ERROR", None)
            kept += 1
    assert kept > 0
    assert set(store.alerts) == set(ids)


def test_a_check_error_alert_with_a_case_open_is_not_replaced(tmp_path: Path) -> None:
    model, _ = _model(tmp_path, hot=True)
    missing = load_model(C1Config("aml-1/r09", "a" * 64, 0.5), tmp_path, CFG)
    th = c1_thresholds(load_thresholds(), _c1())
    store = InMemoryAlertStore()
    frame = _frame()
    replay_aml_windows(frame, model=missing, thresholds=th, fx=FX, store=store)
    store.alerts = {
        k: a.model_copy(update={"case_id": f"case-{a.alert_id}"})
        for k, a in store.alerts.items()
    }
    before = dict(store.alerts)

    assert (
        replay_aml_windows(frame, model=model, thresholds=th, fx=FX, store=store) == []
    )
    assert store.alerts == before


def test_two_accounts_never_share_an_alert_id(tmp_path: Path) -> None:
    missing = load_model(C1Config("aml-1/r09", "a" * 64, 0.5), tmp_path, CFG)
    th = c1_thresholds(load_thresholds(), _c1())
    one = _frame().iloc[:1]
    # "a.b/c" and "a/b.c" are both valid accounts; a "." for the "/" would merge them
    frame = pd.concat(
        [one.assign(from_account="a.b/c"), one.assign(from_account="a/b.c")]
    )

    opened = replay_aml_windows(
        frame, model=missing, thresholds=th, fx=FX, store=InMemoryAlertStore()
    )

    assert len({a.alert_id for a in opened}) == len(opened) == 2
    assert all("/" not in a.alert_id for a in opened)
