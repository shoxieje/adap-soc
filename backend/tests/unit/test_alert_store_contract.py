"""The rules every `AlertStore` keeps (`ekyc.service.monitoring.AlertStore`), run against each store.

To put another in-memory store under the same rules: write a factory like `_in_memory` that
returns a `StoreUnderTest` for it and add it to `STORES`. A store that needs Postgres runs the
same tests from `tests/integration` with its own `sut` fixture, as the alert table's does
(`tests/integration/crud/test_alert_store.py`). `StoreUnderTest` is the store
plus three ways to look inside it, because `open` is the only method the store has.

The rules: one alert per `(account_id, window_start)`; a scored alert is never replaced; a
CHECK_ERROR alert never replaces anything; a CHECK_ERROR alert with no case open is replaced
by the scored alert of the same window, under the same `alert_id`; `open` says whether it
stored; the explanation is kept under the alert's `explanation_ref`.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

import pytest

from ekyc.contracts.alert import (
    Alert,
    AlertExplanation,
    FeatureContribution,
    TransactionExplanation,
)
from ekyc.risk.replay.store import AlertSink, InMemoryAlertStore

DAY = datetime(2022, 9, 9)


@dataclass
class StoreUnderTest:
    store: AlertSink
    alert: Callable[
        [str, datetime], Alert | None
    ]  # the stored alert of (account, window)
    explanation: Callable[[str], AlertExplanation | None]  # by `explanation_ref`
    open_case: Callable[
        [str, datetime, str], None
    ]  # a reviewer opens a case on an alert


def _in_memory() -> StoreUnderTest:
    store = InMemoryAlertStore()

    def open_case(account: str, window: datetime, case_id: str) -> None:
        key = (account, window)
        store.alerts[key] = store.alerts[key].model_copy(update={"case_id": case_id})

    return StoreUnderTest(
        store,
        lambda account, window: store.alerts.get((account, window)),
        store.explanations.get,
        open_case,
    )


STORES = {"in-memory": _in_memory}


@pytest.fixture(params=list(STORES))
def sut(request: pytest.FixtureRequest) -> StoreUnderTest:
    return STORES[request.param]()


def _explanation(score: float) -> AlertExplanation:
    term = FeatureContribution(feature="from_fan_out", value=7.0, shap=0.25)
    item = TransactionExplanation(transaction_id="1", score=score, contributions=[term])
    return AlertExplanation(model_version="aml-1/r02", items=[item])


def _alert(
    account: str = "1/a",
    window: datetime = DAY,
    *,
    score: float | None = 0.9,
    case_id: str | None = None,
) -> tuple[Alert, AlertExplanation | None]:
    """What the replay builds: the id comes from the account and the window, so a scored
    alert and a CHECK_ERROR alert of the same window share it."""
    alert_id = f"aml-{account.replace('/', '_')}-{window:%Y%m%d}"
    scored = score is not None
    alert = Alert(
        alert_id=alert_id,
        account_id=account,
        window_start=window,
        window_end=window + timedelta(days=1),
        opened_at=window + timedelta(days=1),
        transaction_ids=["1"],
        score=score,
        threshold=0.5,
        explanation_ref=f"alert-explanation/{alert_id}" if scored else None,
        case_id=case_id,
        flag=None if scored else "CHECK_ERROR",
        error_reasons=[] if scored else ["MODEL_MISSING"],
    )
    return alert, _explanation(score) if score is not None else None


def test_open_stores_a_new_alert_and_says_so(sut: StoreUnderTest) -> None:
    alert, explanation = _alert()

    assert sut.store.open(alert, explanation) is True
    assert sut.alert("1/a", DAY) == alert


def test_an_alert_is_unique_by_account_and_window(sut: StoreUnderTest) -> None:
    first, expl = _alert()
    assert sut.store.open(first, expl) is True

    other_account, e1 = _alert("1/b")
    other_window, e2 = _alert(window=DAY + timedelta(days=1))
    assert sut.store.open(other_account, e1) is True
    assert sut.store.open(other_window, e2) is True

    again, e3 = _alert(score=0.99)  # same account and window, a different score
    assert sut.store.open(again, e3) is False
    assert sut.alert("1/a", DAY) == first


def test_a_scored_alert_is_never_replaced(sut: StoreUnderTest) -> None:
    scored, expl = _alert(score=0.7)
    sut.store.open(scored, expl)

    error, _ = _alert(score=None)
    assert sut.store.open(error, None) is False
    better, e = _alert(score=0.95)
    assert sut.store.open(better, e) is False

    assert sut.alert("1/a", DAY) == scored
    assert sut.explanation(scored.explanation_ref or "") == expl


def test_a_check_error_alert_replaces_nothing(sut: StoreUnderTest) -> None:
    error, _ = _alert(score=None)
    assert sut.store.open(error, None) is True
    assert sut.store.open(error, None) is False  # replayed again: nothing new
    assert sut.alert("1/a", DAY) == error


def test_a_scored_alert_replaces_a_check_error_alert_with_no_case(
    sut: StoreUnderTest,
) -> None:
    error, _ = _alert(score=None)
    sut.store.open(error, None)
    scored, expl = _alert(score=0.8)

    assert sut.store.open(scored, expl) is True

    stored = sut.alert("1/a", DAY)
    assert stored == scored
    assert stored is not None and stored.alert_id == error.alert_id
    assert (stored.flag, stored.error_reasons) == (None, [])


def test_a_check_error_alert_with_a_case_open_is_kept(sut: StoreUnderTest) -> None:
    error, _ = _alert(score=None)
    sut.store.open(error, None)
    sut.open_case("1/a", DAY, "case-1")
    scored, expl = _alert(score=0.8)

    assert sut.store.open(scored, expl) is False

    stored = sut.alert("1/a", DAY)
    assert stored is not None
    assert (stored.score, stored.flag, stored.case_id) == (
        None,
        "CHECK_ERROR",
        "case-1",
    )
    assert sut.explanation(scored.explanation_ref or "") is None  # not stored either


def test_the_explanation_is_kept_under_the_alerts_reference(
    sut: StoreUnderTest,
) -> None:
    alert, expl = _alert(score=0.9)
    sut.store.open(alert, expl)

    assert alert.explanation_ref is not None
    assert sut.explanation(alert.explanation_ref) == expl


def test_a_check_error_alert_has_no_explanation(sut: StoreUnderTest) -> None:
    error, _ = _alert(score=None)
    sut.store.open(error, None)

    assert error.explanation_ref is None
    assert sut.explanation(f"alert-explanation/{error.alert_id}") is None


def test_a_replacing_alert_brings_its_explanation(sut: StoreUnderTest) -> None:
    error, _ = _alert(score=None)
    sut.store.open(error, None)
    scored, expl = _alert(score=0.8)
    sut.store.open(scored, expl)

    assert scored.explanation_ref is not None
    assert sut.explanation(scored.explanation_ref) == expl
