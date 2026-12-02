"""On Postgres: the money tools say the demo bank is not loaded when the range has alerts but
`bank_transaction` has no row of its days, and stop saying it once a row is there."""

from collections.abc import Generator
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete, update
from sqlmodel import Session, col, select

from app.chatbot.tools_analytics import (
    BANK_NOT_LOADED,
    get_aml_summary,
    get_channel_and_currency_breakdown,
)
from app.models import AlertRow, BankTransaction, BusinessClock

RUN = "chatbot-it-bank-note"
D7, D8 = date(2022, 9, 7), date(2022, 9, 8)
TXN_ID = 9_300_000_001  # apart from the other seeds
RANGE = {"start_date": "2022-09-07", "end_date": "2022-09-08", "calendar_mode": "file"}


def _alert(alert_id: str, d: date) -> AlertRow:
    start = datetime.combine(d, time())
    return AlertRow(
        run_id=RUN,
        alert_id=alert_id,
        account_id="BN/A",
        counterparty_account_ids=[],
        window_start=start,
        window_end=start + timedelta(days=1),
        opened_at=start + timedelta(days=1),
        transaction_ids=[str(TXN_ID)],
        velocity_rule_hits=["BURST_OUT"],
        error_reasons=[],
        model_version="aml-1/r04",
        threshold=0.0529,
        score=0.4,
    )


def _txn(txn_id: int) -> BankTransaction:
    return BankTransaction(
        txn_id=txn_id,
        at=datetime.combine(D7, time(9)),
        from_account="BN/A",
        to_account="BN/B",
        amount_paid=Decimal("12.50"),
        payment_currency="US Dollar",
        amount_received=Decimal("12.50"),
        receiving_currency="US Dollar",
        payment_format="ACH",
    )


@pytest.fixture
def seeded(db: Session) -> Generator[None]:
    was_current = db.exec(
        select(BusinessClock.run_id).where(col(BusinessClock.is_current))
    ).all()
    db.connection().execute(update(BusinessClock).values(is_current=False))
    db.add(BusinessClock(run_id=RUN, offset_days=0, last_day=D8, is_current=True))
    db.add_all([_alert("A1", D7), _alert("A2", D8)])
    db.commit()
    try:
        yield
    finally:
        db.rollback()
        conn = db.connection()
        conn.execute(delete(AlertRow).where(col(AlertRow.run_id) == RUN))
        conn.execute(
            delete(BankTransaction).where(
                col(BankTransaction.txn_id).between(TXN_ID, TXN_ID + 9)
            )
        )
        conn.execute(delete(BusinessClock).where(col(BusinessClock.run_id) == RUN))
        if was_current:
            conn.execute(
                update(BusinessClock)
                .where(col(BusinessClock.run_id) == was_current[0])
                .values(is_current=True)
            )
        db.commit()
        db.expunge_all()


@pytest.mark.usefixtures("seeded")
def test_no_bank_row_gives_the_note_and_the_same_counts(db: Session) -> None:
    assert (
        db.exec(
            select(BankTransaction).where(
                col(BankTransaction.at) < datetime(2022, 9, 9)
            )
        ).first()
        is None
    )
    out = get_aml_summary(db, **RANGE)
    assert out["status"] == "ok"
    assert out["data"]["total_alerts"] == 2
    assert out["data"]["flagged_volume_usd_estimate_fx_v1"] == "0.00"
    assert BANK_NOT_LOADED in out["meta"]["note"]
    assert (
        BANK_NOT_LOADED
        in get_channel_and_currency_breakdown(db, **RANGE)["meta"]["note"]
    )


@pytest.mark.usefixtures("seeded")
@pytest.mark.parametrize(
    "txn_id", [TXN_ID, TXN_ID + 1]
)  # the alerts' own, or any other
def test_a_bank_row_of_the_days_removes_the_note(db: Session, txn_id: int) -> None:
    db.add(_txn(txn_id))
    db.commit()
    note = get_aml_summary(db, **RANGE)["meta"]["note"]
    assert note is None or BANK_NOT_LOADED not in note
