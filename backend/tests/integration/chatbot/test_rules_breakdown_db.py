"""`get_top_flagged_rules` and `get_channel_and_currency_breakdown` on Postgres.

The seed: an earlier run and the current one; the current run has played 7 and 8 Sep, and
holds rows of 9 Sep it has not played; one alert has 60 transactions (more than the 50
`alert.transactions` keeps); one flagged transaction is after what the bank has seen; one alert
pays in two formats; one is a CHECK_ERROR with no explanation.
"""

from collections.abc import Generator
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import delete, update
from sqlmodel import Session, col, select

from app.chatbot.tools_analytics import (
    get_channel_and_currency_breakdown,
    get_top_flagged_rules,
)
from app.models import AlertRow, BankTransaction, BusinessClock
from ekyc.contracts.alert import (
    AlertExplanation,
    FeatureContribution,
    TransactionExplanation,
)
from ekyc.contracts.chatbot import BreakdownData, ToolResponse, TopRulesData
from ekyc.risk.aml.fx import cached_fx, to_usd

OLD, NOW = "chatbot-it6-old", "chatbot-it6-now"
D7, D8, D9 = date(2022, 9, 7), date(2022, 9, 8), date(2022, 9, 9)
BASE_ID = 9_200_000_000  # far above the file's row indexes, apart from PR 5's seed


def _at(d: date, hour: int = 10) -> datetime:
    return datetime.combine(d, time(hour))


def _txn(
    n: int, at: datetime, amount: str, paid: str, fmt: str, received: str | None = None
) -> BankTransaction:
    return BankTransaction(
        txn_id=BASE_ID + n,
        at=at,
        from_account="IT6/X",
        to_account="IT6/Y",
        amount_paid=Decimal(amount),
        payment_currency=paid,
        amount_received=Decimal(amount),
        receiving_currency=received or paid,
        payment_format=fmt,
    )


def _txns() -> list[BankTransaction]:
    """New rows on each call: an ORM object added once stays in the session."""
    return [
        # A1, 7 Sep: 60 rows, US Dollar ACH, 1.005 each
        *(_txn(i, _at(D7), "1.005", "US Dollar", "ACH") for i in range(60)),
        # A2, 7 Sep, the CHECK_ERROR alert: Wire (paid in Euro, received in US Dollar) and Cash
        _txn(60, _at(D7), "200.50", "Euro", "Wire", received="US Dollar"),
        _txn(61, _at(D7), "99.50", "Euro", "Cash"),
        # A3, 8 Sep: Yen ACH, US Dollar Wire, and one Wire row after what the bank has seen
        _txn(62, _at(D8), "15000", "Yen", "ACH"),
        _txn(63, _at(D8), "70", "US Dollar", "Wire"),
        _txn(64, _at(D9, 1), "999999", "US Dollar", "Wire"),
        # A4, 9 Sep (not played), and the earlier run's alert: Bitcoin, never shown
        _txn(65, _at(D9), "5", "Bitcoin", "Bitcoin"),
        _txn(66, _at(D7), "7", "Bitcoin", "Bitcoin"),
    ]


def _explanation(*terms: tuple[str, float | None, float]) -> dict[str, Any]:
    return AlertExplanation(
        model_version="aml-1/r02",
        items=[
            TransactionExplanation(
                transaction_id=str(BASE_ID),
                score=0.6,
                contributions=[
                    FeatureContribution(feature=f, value=v, shap=s) for f, v, s in terms
                ],
            )
        ],
    ).model_dump(mode="json")


def _alert(
    run: str, alert_id: str, d: date, account: str, ids: list[int], **kw: Any
) -> AlertRow:
    start = datetime.combine(d, time())
    return AlertRow(
        run_id=run,
        alert_id=alert_id,
        account_id=account,
        counterparty_account_ids=[],
        window_start=start,
        window_end=start + timedelta(days=1),
        opened_at=start + timedelta(days=1),
        transaction_ids=[str(BASE_ID + i) for i in ids],
        velocity_rule_hits=kw.pop("rules", []),
        error_reasons=[],
        model_version="aml-1/r02",
        threshold=0.0529,
        **kw,
    )


@pytest.fixture
def seeded(db: Session) -> Generator[None]:
    was_current = db.exec(
        select(BusinessClock.run_id).where(col(BusinessClock.is_current))
    ).all()
    db.connection().execute(update(BusinessClock).values(is_current=False))
    db.add(BusinessClock(run_id=OLD, offset_days=0, last_day=D9, is_current=False))
    db.add(BusinessClock(run_id=NOW, offset_days=0, last_day=D8, is_current=True))
    db.add_all(_txns())
    fan = _explanation(("from_fan_out", 12, 0.5), ("RAPID_FAN_OUT", 1, 0.4))
    db.add_all(
        [
            _alert(
                NOW,
                "A1",
                D7,
                "IT6/X",
                list(range(60)),
                score=0.6,
                rules=["RAPID_FAN_OUT", "BURST_OUT"],
                explanation=fan,
            ),
            _alert(NOW, "A2", D7, "IT6/Y", [60, 61], flag="CHECK_ERROR"),
            _alert(
                NOW,
                "A3",
                D8,
                "IT6/X",
                [62, 63, 64],
                score=0.3,
                rules=["BURST_OUT"],
                explanation=_explanation(
                    ("from_fan_out", 3, 0.1), ("from_n_txns", 9, -0.2)
                ),
            ),
            _alert(NOW, "A4", D9, "IT6/Z", [65], score=0.9, rules=["PASS_THROUGH"]),
            _alert(OLD, "A1", D7, "IT6/W", [66], score=0.99, rules=["PASS_THROUGH"]),
        ]
    )
    db.commit()
    try:
        yield
    finally:
        db.rollback()
        conn = db.connection()
        conn.execute(delete(AlertRow).where(col(AlertRow.run_id).in_([OLD, NOW])))
        conn.execute(
            delete(BankTransaction).where(
                col(BankTransaction.txn_id).between(BASE_ID, BASE_ID + 999)
            )
        )
        conn.execute(
            delete(BusinessClock).where(col(BusinessClock.run_id).in_([OLD, NOW]))
        )
        if was_current:
            conn.execute(
                update(BusinessClock)
                .where(col(BusinessClock.run_id) == was_current[0])
                .values(is_current=True)
            )
        db.commit()
        db.expunge_all()  # the next seed starts from new objects


def _ok(out: dict[str, Any]) -> dict[str, Any]:
    ToolResponse.model_validate(out)
    assert out["status"] == "ok", out
    return out


@pytest.mark.usefixtures("seeded")
def test_the_rules_read_the_current_run_and_its_played_days_only(db: Session) -> None:
    out = _ok(
        get_top_flagged_rules(db, "2022-09-01", "2022-09-30", calendar_mode="file")
    )
    d = TopRulesData.model_validate(out["data"])
    assert out["meta"]["run_id"] == NOW
    assert d.total_alerts_analyzed == 3
    counts = {r.rule_id: r.alert_count for r in d.velocity_rules_ranking}
    assert counts == {
        "BURST_OUT": 2,
        "RAPID_FAN_OUT": 1,
    }  # no PASS_THROUGH: 9 Sep, old run


@pytest.mark.usefixtures("seeded")
def test_a_rules_money_has_every_transaction_and_none_after_what_was_seen(
    db: Session,
) -> None:
    d = TopRulesData.model_validate(
        _ok(
            get_top_flagged_rules(db, "2022-09-07", "2022-09-08", calendar_mode="file")
        )["data"]
    )
    rows = {r.rule_id: r for r in d.velocity_rules_ranking}
    fx = cached_fx()
    a1 = to_usd(Decimal("1.005"), "US Dollar", fx) * 60
    a3 = to_usd(Decimal("15000"), "Yen", fx) + to_usd(Decimal("70"), "US Dollar", fx)
    assert Decimal(rows["RAPID_FAN_OUT"].flagged_volume_usd_estimate_fx_v1) == a1
    assert Decimal(rows["BURST_OUT"].flagged_volume_usd_estimate_fx_v1) == a1 + a3


@pytest.mark.usefixtures("seeded")
def test_the_reasons_skip_the_check_error_and_say_so(db: Session) -> None:
    out = _ok(
        get_top_flagged_rules(db, "2022-09-07", "2022-09-08", calendar_mode="file")
    )
    reasons = {r["reason_code"]: r for r in out["data"]["shap_reasons_ranking"]}
    assert set(reasons) == {"FAN_OUT_COUNTERPARTIES"}  # TXN_COUNT lowered the score
    assert reasons["FAN_OUT_COUNTERPARTIES"]["alert_count"] == 2
    assert "Bỏ qua 1" in out["meta"]["note"] and "CHECK_ERROR: 1" in out["meta"]["note"]


@pytest.mark.usefixtures("seeded")
def test_the_breakdown_reads_every_transaction_and_none_after_what_was_seen(
    db: Session,
) -> None:
    d = BreakdownData.model_validate(
        _ok(
            get_channel_and_currency_breakdown(
                db, "2022-09-01", "2022-09-30", calendar_mode="file"
            )
        )["data"]
    )
    # the rows read, the same the amounts add up: 61 ACH + 2 Wire + 1 Cash, not the row after
    # `until` (`cardinality(transaction_ids)` would say 65)
    assert d.total_flagged_transactions == 64
    assert d.cross_currency_transactions == 1
    formats = {r.payment_format: r for r in d.by_payment_format}
    assert set(formats) == {"ACH", "Wire", "Cash"}  # no Bitcoin: 9 Sep and the old run
    assert formats["ACH"].flagged_transaction_count == 61
    assert formats["Wire"].flagged_transaction_count == 2  # not the row after `until`
    currencies = {r.currency: r for r in d.by_currency}
    assert Decimal(currencies["US Dollar"].total_amount_paid_exact) == (
        Decimal("1.005") * 60 + 70
    )
    assert Decimal(currencies["Euro"].total_amount_paid_exact) == Decimal("300.00")
    assert currencies["US Dollar"].flagged_transaction_count == 61


@pytest.mark.usefixtures("seeded")
def test_an_alert_in_several_formats_is_in_every_one(db: Session) -> None:
    d = BreakdownData.model_validate(
        _ok(
            get_channel_and_currency_breakdown(
                db,
                "2022-09-07",
                "2022-09-08",
                calendar_mode="file",
                breakdown_by="payment_format",
            )
        )["data"]
    )
    touching = {r.payment_format: r.alerts_touching_count for r in d.by_payment_format}
    assert touching == {"ACH": 2, "Wire": 2, "Cash": 1}  # A2 in Wire and Cash
    assert d.by_currency == []
