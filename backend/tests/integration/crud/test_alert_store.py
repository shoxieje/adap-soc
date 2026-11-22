"""`SqlAlertStore` on real Postgres, under the rules every `AlertStore` keeps.

The suite is `tests/unit/test_alert_store_contract.py`, imported test by test (a test added
there is added to the import list here); only the `sut` fixture is this file's, so the alert table is held to exactly the rules the in-memory store is.
"""

import uuid
from collections.abc import Generator
from datetime import datetime

import pytest
from sqlmodel import Session, col, select, update

from app.alert_store import SqlAlertStore
from app.models import AlertRow
from ekyc.contracts.alert import Alert, AlertExplanation
from tests.unit.test_alert_store_contract import (  # the whole suite, run again here
    DAY,
    StoreUnderTest,
    _alert,
    test_a_check_error_alert_has_no_explanation,
    test_a_check_error_alert_replaces_nothing,
    test_a_check_error_alert_with_a_case_open_is_kept,
    test_a_replacing_alert_brings_its_explanation,
    test_a_scored_alert_is_never_replaced,
    test_a_scored_alert_replaces_a_check_error_alert_with_no_case,
    test_an_alert_is_unique_by_account_and_window,
    test_open_stores_a_new_alert_and_says_so,
    test_the_explanation_is_kept_under_the_alerts_reference,
)


def _store(session: Session, run_id: str) -> StoreUnderTest:
    store = SqlAlertStore(session, run_id=run_id)

    def alert(account: str, window: datetime) -> Alert | None:
        row = session.exec(
            select(AlertRow).where(
                AlertRow.run_id == run_id,
                AlertRow.account_id == account,
                AlertRow.window_start == window,
            )
        ).first()
        return row.to_alert() if row else None

    def explanation(ref: str) -> AlertExplanation | None:
        row = session.exec(
            select(AlertRow).where(
                AlertRow.run_id == run_id, AlertRow.explanation_ref == ref
            )
        ).first()
        return row.to_explanation() if row else None

    def open_case(account: str, window: datetime, case_id: str) -> None:
        session.execute(
            update(AlertRow)
            .where(
                col(AlertRow.run_id) == run_id,
                col(AlertRow.account_id) == account,
                col(AlertRow.window_start) == window,
            )
            .values(case_id=case_id)
        )

    return StoreUnderTest(store, alert, explanation, open_case)


@pytest.fixture
def sut(db: Session) -> Generator[StoreUnderTest]:
    yield _store(db, f"test-{uuid.uuid4().hex[:8]}")
    db.rollback()


def test_two_runs_keep_their_own_alerts(db: Session) -> None:
    first, second = (_store(db, f"run-{uuid.uuid4().hex[:8]}") for _ in range(2))
    alert, expl = _alert()

    assert first.store.open(alert, expl) is True
    assert second.store.open(alert, expl) is True  # a reset replays the same day
    assert first.alert("1/a", DAY) == second.alert("1/a", DAY) == alert
    db.rollback()


__all__ = [
    "test_open_stores_a_new_alert_and_says_so",
    "test_an_alert_is_unique_by_account_and_window",
    "test_a_scored_alert_is_never_replaced",
    "test_a_check_error_alert_replaces_nothing",
    "test_a_scored_alert_replaces_a_check_error_alert_with_no_case",
    "test_a_check_error_alert_with_a_case_open_is_kept",
    "test_the_explanation_is_kept_under_the_alerts_reference",
    "test_a_check_error_alert_has_no_explanation",
    "test_a_replacing_alert_brings_its_explanation",
]
