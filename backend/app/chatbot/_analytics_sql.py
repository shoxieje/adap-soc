"""The reads behind the 2A analytics tools: stored rows as they are, nothing computed.

Each statement is built by a pure function, so a unit test compiles it; `read_facts` runs
three of them, `read_explanations` and `read_drift` one each. Every statement is fixed here:
no SQL comes from the model or the user. Three rules hold in each:

- **the current run only**: `alert.run_id` and `drift_report.run_id` are the run of
  `business_clock`; an earlier run's rows stay in the tables after a reset;
- **the days asked only**: the file days `_common.resolve_window` kept, which are replay days
  the run has played;
- **what the bank has seen only**: `bank_transaction.at < Seen.until` (`app.bank.seen_for`).
  The table holds the file up to 10 Sep, played or not.

Money is `bank_transaction` for the alert's `transaction_ids` (`txn_id = ANY(...::bigint[])`,
the primary key), never `alert.transactions`, which keeps at most 50 rows an alert.

An alert's review status is `coalesce(review_case.status, 'open')`, and its outcome the
newest decision of its case, ordered as `ALERT_STATE_SQL` (`app/bank.py`) orders them.
"""

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, NamedTuple

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Select,
    and_,
    any_,
    cast,
    exists,
    func,
    select,
)
from sqlmodel import Session, col

from app.models import (
    AlertRow,
    BankTransaction,
    DecisionRow,
    DriftReportRow,
    ReviewCase,
)
from ekyc.contracts.alert import AlertExplanation


class AlertFact(NamedTuple):
    alert_id: str
    account_id: str
    file_day: date
    flag: str | None
    score: float | None
    threshold: float | None
    model_version: str | None
    rule_hits: tuple[str, ...]
    txn_count: int  # cardinality(alert.transaction_ids)
    review_status: str  # open | in_review | decided
    outcome: str | None  # the newest decision of the alert's case


class TxnFact(NamedTuple):
    """One flagged transaction's paying leg, under the alert that flagged it, and the
    currency it was received in (None when a caller builds a row without it)."""

    alert_id: str
    payment_format: str
    currency: str
    amount_paid: Decimal
    receiving_currency: str | None = None


class DayFact(NamedTuple):
    file_day: date
    txn_count: int
    score_psi: float | None
    drift_flagged: bool


class DriftFact(NamedTuple):
    """One played day's `drift_report` row, as stored."""

    file_day: date
    txn_count: int
    alert_count: int
    score_psi: float | None
    feature_psi: dict[str, float]
    flagged: bool


class Facts(NamedTuple):
    alerts: tuple[AlertFact, ...]
    txns: tuple[TxnFact, ...]
    days: tuple[DayFact, ...]


def _starts(file_days: Sequence[date]) -> list[datetime]:
    """The days as `window_start` stores them: the file's naive midnight (D-040)."""
    return [datetime.combine(d, time()) for d in file_days]


def alerts_stmt(run_id: str, file_days: Sequence[date]) -> Select[Any]:
    newest = (
        select(col(DecisionRow.outcome))
        .where(col(DecisionRow.case_id) == col(ReviewCase.case_id))
        .order_by(
            col(DecisionRow.created_at).desc(), col(DecisionRow.decision_id).desc()
        )
        .limit(1)
        .scalar_subquery()
    )
    return (
        select(
            col(AlertRow.alert_id),
            col(AlertRow.account_id),
            col(AlertRow.window_start),
            col(AlertRow.flag),
            col(AlertRow.score),
            col(AlertRow.threshold),
            col(AlertRow.model_version),
            col(AlertRow.velocity_rule_hits),
            func.cardinality(col(AlertRow.transaction_ids)),
            func.coalesce(col(ReviewCase.status), "open"),
            newest,
        )
        .select_from(AlertRow)
        .outerjoin(
            ReviewCase,
            and_(
                col(ReviewCase.run_id) == col(AlertRow.run_id),
                col(ReviewCase.alert_id) == col(AlertRow.alert_id),
            ),
        )
        .where(
            col(AlertRow.run_id) == run_id,
            col(AlertRow.window_start).in_(_starts(file_days)),
        )
        .order_by(col(AlertRow.window_start), col(AlertRow.alert_id))
    )


def txns_stmt(run_id: str, file_days: Sequence[date], until: datetime) -> Select[Any]:
    return (
        select(
            col(AlertRow.alert_id),
            col(BankTransaction.payment_format),
            col(BankTransaction.payment_currency),
            col(BankTransaction.amount_paid),
            col(BankTransaction.receiving_currency),
        )
        .select_from(AlertRow)
        .join(
            BankTransaction,
            col(BankTransaction.txn_id)
            == any_(cast(col(AlertRow.transaction_ids), ARRAY(BigInteger))),
        )
        .where(
            col(AlertRow.run_id) == run_id,
            col(AlertRow.window_start).in_(_starts(file_days)),
            col(BankTransaction.at) < until,
        )
    )


def days_stmt(run_id: str, file_days: Sequence[date]) -> Select[Any]:
    return (
        select(
            col(DriftReportRow.window_start),
            col(DriftReportRow.txn_count),
            col(DriftReportRow.score_psi),
            col(DriftReportRow.flagged),
        )
        .where(
            col(DriftReportRow.run_id) == run_id,
            col(DriftReportRow.window_start).in_(_starts(file_days)),
        )
        .order_by(col(DriftReportRow.window_start))
    )


def bank_rows_stmt(file_days: Sequence[date], until: datetime) -> Select[Any]:
    """Whether `bank_transaction` holds a row of the days, before what the bank has seen."""
    start = datetime.combine(min(file_days), time())
    end = min(until, datetime.combine(max(file_days), time()) + timedelta(days=1))
    return select(
        exists().where(
            col(BankTransaction.at) >= start,
            col(BankTransaction.at) < end,
        )
    )


def bank_has_rows(session: Session, file_days: Sequence[date], until: datetime) -> bool:
    """`bank_rows_stmt`: false when the demo bank was not loaded for these days."""
    return bool(session.connection().execute(bank_rows_stmt(file_days, until)).scalar())


def drift_stmt(run_id: str, file_days: Sequence[date]) -> Select[Any]:
    return (
        select(
            col(DriftReportRow.window_start),
            col(DriftReportRow.txn_count),
            col(DriftReportRow.alert_count),
            col(DriftReportRow.score_psi),
            col(DriftReportRow.feature_psi),
            col(DriftReportRow.flagged),
        )
        .where(
            col(DriftReportRow.run_id) == run_id,
            col(DriftReportRow.window_start).in_(_starts(file_days)),
        )
        .order_by(col(DriftReportRow.window_start))
    )


def read_drift(
    session: Session, run_id: str, file_days: Sequence[date]
) -> tuple[DriftFact, ...]:
    """The stored drift reports of `run_id`'s `file_days`."""
    rows = session.connection().execute(drift_stmt(run_id, file_days))
    return tuple(
        DriftFact(
            file_day=start.date(),
            txn_count=txns,
            alert_count=alerts,
            score_psi=psi,
            feature_psi=dict(features),
            flagged=flagged,
        )
        for start, txns, alerts, psi, features, flagged in rows
    )


def explanations_stmt(run_id: str, file_days: Sequence[date]) -> Select[Any]:
    return select(col(AlertRow.alert_id), col(AlertRow.explanation)).where(
        col(AlertRow.run_id) == run_id,
        col(AlertRow.window_start).in_(_starts(file_days)),
    )


def read_explanations(
    session: Session, run_id: str, file_days: Sequence[date]
) -> dict[str, AlertExplanation | None]:
    """Each alert's SHAP explanation (`AlertRow.to_explanation`), None when it has none."""
    return {
        r[0]: None if r[1] is None else AlertExplanation.model_validate(r[1])
        for r in session.connection().execute(explanations_stmt(run_id, file_days))
    }


def read_facts(
    session: Session, run_id: str, file_days: Sequence[date], until: datetime
) -> Facts:
    """The alerts, their flagged transactions and the monitoring of `file_days`, read only."""
    conn = session.connection()
    alerts = tuple(
        AlertFact(
            alert_id=r[0],
            account_id=r[1],
            file_day=r[2].date(),
            flag=r[3],
            score=r[4],
            threshold=r[5],
            model_version=r[6],
            rule_hits=tuple(r[7]),
            txn_count=int(r[8] or 0),
            review_status=r[9],
            outcome=r[10],
        )
        for r in conn.execute(alerts_stmt(run_id, file_days))
    )
    txns = tuple(
        TxnFact(
            alert_id=r[0],
            payment_format=r[1].strip(),
            currency=r[2].strip(),
            amount_paid=Decimal(r[3]),
            receiving_currency=r[4].strip(),
        )
        for r in conn.execute(txns_stmt(run_id, file_days, until))
    )
    days = tuple(
        DayFact(
            file_day=r[0].date(),
            txn_count=int(r[1]),
            score_psi=r[2],
            drift_flagged=bool(r[3]),
        )
        for r in conn.execute(days_stmt(run_id, file_days))
    )
    return Facts(alerts=alerts, txns=txns, days=days)
