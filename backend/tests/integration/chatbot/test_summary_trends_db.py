"""`get_aml_summary` and `get_aml_trends` on Postgres: what they read, and that their numbers
are the app's own counts (`_clock`) and the survey's reference SQL (khảo sát A4).

The seed: an earlier run and the current one; the current run has played 7 and 8 Sep, and
holds rows of 9 Sep it has not played; one alert has 60 transactions (more than the 50
`alert.transactions` keeps); one flagged transaction is after what the bank has seen; the
money is in three currencies; the cases are open, in review and decided twice over.
"""

from collections.abc import Generator
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import delete, text, update
from sqlmodel import Session, col, select

from app.api.routes.replay import _clock
from app.chatbot.tools_analytics import get_aml_summary, get_aml_trends
from app.models import (
    AlertRow,
    BankTransaction,
    BusinessClock,
    DecisionRow,
    DriftReportRow,
    ReviewCase,
)
from ekyc.contracts.chatbot import DayTrendPoint, SummaryData, ToolResponse, TrendsData
from ekyc.risk.aml.fx import cached_fx, to_usd

OLD, NOW = "chatbot-it-old", "chatbot-it-now"
OFFSET = 100
D7, D8, D9 = date(2022, 9, 7), date(2022, 9, 8), date(2022, 9, 9)
BASE_ID = 9_100_000_000  # far above the file's row indexes


def _at(d: date, hour: int = 10) -> datetime:
    return datetime.combine(d, time(hour))


def _txn(n: int, at: datetime, amount: str, currency: str, fmt: str) -> BankTransaction:
    return BankTransaction(
        txn_id=BASE_ID + n,
        at=at,
        from_account="IT/X",
        to_account="IT/Y",
        amount_paid=Decimal(amount),
        payment_currency=currency,
        amount_received=Decimal(amount),
        receiving_currency=currency,
        payment_format=fmt,
    )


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


def _drift(
    run: str, d: date, txns: int, psi: float | None, flagged: bool
) -> DriftReportRow:
    start = datetime.combine(d, time())
    return DriftReportRow(
        run_id=run,
        window_start=start,
        window_end=start + timedelta(days=1),
        txn_count=txns,
        alert_count=0,
        alert_rate=0.0,
        score_psi=psi,
        feature_psi={},
        flagged=flagged,
    )


def _decision(did: str, case_id: str, outcome: str, at: datetime) -> DecisionRow:
    return DecisionRow(
        decision_id=did,
        case_id=case_id,
        outcome=outcome,
        decided_by="reviewer",
        rule_trace=[],
        flags=[],
        policy_version="it",
        created_at=at,
    )


def _txns() -> list[BankTransaction]:
    """New rows on each call: an ORM object added once stays in the session, and adding it
    again after the cleanup deleted its row would insert nothing."""
    return (
        # A1, 7 Sep: 60 rows, US Dollar ACH, 1.005 each, so the cents round per row
        [_txn(i, _at(D7), "1.005", "US Dollar", "ACH") for i in range(60)]
        # A2, 7 Sep, the CHECK_ERROR alert: Euro Wire
        + [
            _txn(60, _at(D7), "200.50", "Euro", "Wire"),
            _txn(61, _at(D7), "99.50", "Euro", "Wire"),
        ]
        # A3, 8 Sep: Yen ACH and US Dollar Wire, and one row after what the bank has seen
        + [
            _txn(62, _at(D8), "15000", "Yen", "ACH"),
            _txn(63, _at(D8), "70", "US Dollar", "Wire"),
        ]
        + [_txn(64, _at(D9, 1), "999999", "US Dollar", "Wire")]
        # A4, 9 Sep (not played) and the earlier run's alert
        + [
            _txn(65, _at(D9), "5", "US Dollar", "ACH"),
            _txn(66, _at(D7), "7", "US Dollar", "ACH"),
        ]
    )


@pytest.fixture
def seeded(db: Session) -> Generator[None]:
    was_current = db.exec(
        select(BusinessClock.run_id).where(col(BusinessClock.is_current))
    ).all()
    db.connection().execute(update(BusinessClock).values(is_current=False))
    db.add(BusinessClock(run_id=OLD, offset_days=0, last_day=D9, is_current=False))
    db.add(BusinessClock(run_id=NOW, offset_days=OFFSET, last_day=D8, is_current=True))
    db.add_all(_txns())
    db.add_all(
        [
            _alert(
                NOW,
                "A1",
                D7,
                "IT/X",
                list(range(60)),
                score=0.6,
                rules=["RAPID_FAN_OUT"],
            ),
            _alert(NOW, "A2", D7, "IT/Y", [60, 61], flag="CHECK_ERROR"),
            _alert(NOW, "A3", D8, "IT/X", [62, 63, 64], score=0.3, rules=["BURST_OUT"]),
            _alert(NOW, "A4", D9, "IT/Z", [65], score=0.9),
            _alert(OLD, "A1", D7, "IT/W", [66], score=0.99),
            _drift(NOW, D7, 1000, 0.02, False),
            _drift(NOW, D8, 2000, 0.31, True),
            _drift(NOW, D9, 5000, 0.5, True),
            _drift(OLD, D7, 9999, 0.0, False),
        ]
    )
    db.flush()
    opened = datetime(2026, 11, 30, tzinfo=UTC)
    db.add_all(
        [
            ReviewCase(
                case_id="it-case-a1",
                kind="transaction_alert",
                status="decided",
                opened_at=opened,
                run_id=NOW,
                alert_id="A1",
                decision_id="it-dec-new",
            ),
            ReviewCase(
                case_id="it-case-a2",
                kind="transaction_alert",
                status="in_review",
                opened_at=opened,
                run_id=NOW,
                alert_id="A2",
            ),
            _decision("it-dec-old", "it-case-a1", "AMBER", opened),
            _decision("it-dec-new", "it-case-a1", "RED", opened + timedelta(hours=1)),
        ]
    )
    db.commit()
    try:
        yield
    finally:
        db.rollback()
        conn = db.connection()
        conn.execute(
            delete(DecisionRow).where(col(DecisionRow.case_id).like("it-case-%"))
        )
        conn.execute(
            delete(ReviewCase).where(col(ReviewCase.case_id).like("it-case-%"))
        )
        conn.execute(delete(AlertRow).where(col(AlertRow.run_id).in_([OLD, NOW])))
        conn.execute(
            delete(DriftReportRow).where(col(DriftReportRow.run_id).in_([OLD, NOW]))
        )
        conn.execute(
            delete(BankTransaction).where(col(BankTransaction.txn_id) >= BASE_ID)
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
def test_the_summary_reads_the_current_run_and_its_played_days_only(
    db: Session,
) -> None:
    out = _ok(get_aml_summary(db, "2022-09-01", "2022-09-30", calendar_mode="file"))
    s = SummaryData.model_validate(out["data"])
    assert out["meta"]["run_id"] == NOW
    assert s.date_range.days_with_data == 2
    assert (
        s.total_transactions_monitored == 3000
    )  # not 9 Sep's 5000, not the old run's 9999
    assert s.total_alerts == 3 and s.check_error_alerts == 1
    assert s.unique_flagged_accounts == 2
    assert (
        s.flagged_transaction_count == 64
    )  # the rows the money adds up, not after `until`
    assert s.risk_score_stats.max_score == 0.6
    assert s.review_status_breakdown.model_dump() == {
        "open": 1,
        "in_review": 1,
        "decided": 1,
    }
    assert s.reviewer_outcome_breakdown.RED_lock == 1  # the newer decision, not AMBER
    assert s.reviewer_outcome_breakdown.AMBER_watch == 0


@pytest.mark.usefixtures("seeded")
def test_the_money_has_every_transaction_and_none_after_what_was_seen(
    db: Session,
) -> None:
    s = SummaryData.model_validate(
        _ok(get_aml_summary(db, "2022-09-07", "2022-09-08", calendar_mode="file"))[
            "data"
        ]
    )
    rows = {r.currency: r for r in s.flagged_volume_by_currency}
    assert (
        rows["US Dollar"].transaction_count == 61
    )  # 60 of A1 and A3's 70; not the 999999
    assert Decimal(rows["US Dollar"].total_amount) == Decimal("1.005") * 60 + 70
    assert Decimal(rows["Euro"].total_amount) == Decimal("300.00")
    assert Decimal(rows["Yen"].total_amount) == Decimal("15000")
    fx = cached_fx()
    usd = sum(
        (to_usd(t.amount_paid, t.payment_currency, fx) for t in _txns()[:64]),
        Decimal("0.00"),
    )
    assert Decimal(s.flagged_volume_usd_estimate_fx_v1) == usd


@pytest.mark.usefixtures("seeded")
def test_the_business_calendar_moves_the_days_by_the_offset(db: Session) -> None:
    shown = (D8 + timedelta(days=OFFSET)).isoformat()
    s = SummaryData.model_validate(_ok(get_aml_summary(db, shown, shown))["data"])
    assert s.total_alerts == 1 and s.total_transactions_monitored == 2000
    empty = get_aml_summary(db, "2022-09-08", "2022-09-08")
    assert empty["status"] == "empty"


@pytest.mark.usefixtures("seeded")
def test_the_trend_matches_the_apps_own_clock(db: Session) -> None:
    out = _ok(get_aml_trends(db, "2022-09-01", "2022-09-30", calendar_mode="file"))
    series = TrendsData.model_validate(out["data"]).series
    run = db.exec(select(BusinessClock).where(BusinessClock.run_id == NOW)).one()
    clock = _clock(db, run)
    assert [p.date for p in series] == [d.day for d in clock.days] == [D7, D8]
    for point, day in zip(series, clock.days, strict=True):
        assert isinstance(point, DayTrendPoint)
        assert point.alert_count == day.alerts
        assert point.txn_count_monitored == day.txn_count
        assert point.score_psi == day.score_psi
        assert point.drift_flagged == day.drift_flagged


SURVEY_DAY_SQL = text(
    """
WITH run AS (SELECT run_id, last_day, (CAST(:d AS date) - offset_days) AS file_day
             FROM business_clock WHERE is_current)
SELECT run.file_day,
       run.last_day IS NOT NULL AND run.file_day <= run.last_day        AS played,
       (SELECT dr.txn_count FROM drift_report dr
         WHERE dr.run_id = run.run_id AND dr.window_start = run.file_day) AS txn_total,
       count(a.alert_id)                                                AS alerts_total,
       count(a.alert_id) FILTER (WHERE a.flag = 'CHECK_ERROR')          AS check_error_alerts,
       (SELECT count(*) FROM alert f
          JOIN bank_transaction t ON t.txn_id = ANY(CAST(f.transaction_ids AS bigint[]))
         WHERE f.run_id = run.run_id AND f.window_start = run.file_day
           AND t.at < run.last_day + 1)                                 AS flagged_txns
FROM run LEFT JOIN alert a ON a.run_id = run.run_id AND a.window_start = run.file_day
GROUP BY run.run_id, run.file_day, run.last_day
"""
)

SURVEY_STATUS_SQL = text(
    """
SELECT coalesce(c.status, 'open') AS case_status, d.outcome, count(*)
FROM alert a
LEFT JOIN review_case c ON c.run_id = a.run_id AND c.alert_id = a.alert_id
LEFT JOIN decision d    ON d.decision_id = c.decision_id
WHERE a.run_id = :run_id AND a.window_start = ANY(:days)
GROUP BY 1, 2
"""
)


@pytest.mark.usefixtures("seeded")
def test_the_numbers_are_the_surveys_reference_sql(db: Session) -> None:
    conn = db.connection()
    for d in (D7, D8):
        shown = (d + timedelta(days=OFFSET)).isoformat()
        ref = conn.execute(SURVEY_DAY_SQL, {"d": shown}).one()
        assert ref.played
        s = SummaryData.model_validate(_ok(get_aml_summary(db, shown, shown))["data"])
        assert (
            s.total_transactions_monitored,
            s.total_alerts,
            s.check_error_alerts,
            s.flagged_transaction_count,
        ) == (ref.txn_total, ref.alerts_total, ref.check_error_alerts, ref.flagged_txns)
    days = [datetime.combine(d, time()) for d in (D7, D8)]
    ref_rows = conn.execute(SURVEY_STATUS_SQL, {"run_id": NOW, "days": days}).all()
    s = SummaryData.model_validate(
        _ok(get_aml_summary(db, "2022-09-07", "2022-09-08", calendar_mode="file"))[
            "data"
        ]
    )
    statuses: dict[str, int] = {}
    reds = 0
    for status, outcome, n in ref_rows:
        statuses[status] = statuses.get(status, 0) + n
        reds += n if outcome == "RED" else 0
    assert {
        k: v for k, v in s.review_status_breakdown.model_dump().items() if v
    } == statuses
    assert s.reviewer_outcome_breakdown.RED_lock == reds


@pytest.mark.usefixtures("seeded")
def test_grouped_trends_read_the_same_rows(db: Session) -> None:
    out = _ok(
        get_aml_trends(
            db, "2022-09-07", "2022-09-08", group_by="currency", calendar_mode="file"
        )
    )
    points = {(p["date"], p["dimension_value"]): p for p in out["data"]["series"]}
    assert points[("2022-09-07", "US Dollar")]["flagged_transaction_count"] == 60
    assert points[("2022-09-08", "US Dollar")]["total_amount_paid"] is not None
    assert Decimal(points[("2022-09-08", "US Dollar")]["total_amount_paid"]) == Decimal(
        "70"
    )
    rules = _ok(
        get_aml_trends(
            db,
            "2022-09-07",
            "2022-09-08",
            group_by="velocity_rule",
            calendar_mode="file",
        )
    )
    hits = {
        (p["date"], p["dimension_value"]): p["alert_count"]
        for p in rules["data"]["series"]
    }
    assert hits[("2022-09-07", "RAPID_FAN_OUT")] == 1
    assert hits[("2022-09-08", "BURST_OUT")] == 1
