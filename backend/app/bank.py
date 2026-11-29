"""The demo bank: who holds which IBM AML account, what of its history the bank has seen, and
whether it is restricted.

Three rules, each read from what is already stored, never kept as a flag of its own:

- **What has happened.** The bank has seen the file up to the end of the last replay day
  played (`business_clock.last_day`); before the first day, the history before the replay
  (1 to 6 Sep). Nothing after the last replay day is ever shown: the file's tail after
  10 Sep holds only laundering rows.
- **Dates.** A screen shows a file timestamp moved by the run's `offset_days`, the business
  calendar of `ekyc.risk.replay.clock`.
- **Restricted.** An account is restricted while one of its alerts in the current run is not
  decided, or was decided "lock" (a RED decision). Dismissing or watching it lifts the
  restriction.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app.models import (
    BankAccount,
    BusinessClock,
    OnboardingSession,
    get_datetime_utc,
)
from app.replay import current_run
from ekyc.contracts.alert import Alert
from ekyc.risk.aml.fx import cached_fx
from ekyc.risk.aml.fx import to_usd as _fx_to_usd
from ekyc.risk.replay.clock import REPLAY_DAYS


class StandardTransaction(BaseModel):
    """A transaction standardized for display: USD amount and business-calendar UTC time."""

    id: str
    at: datetime
    from_account: str
    to_account: str
    amount_usd: Decimal
    format: str


def to_usd(amount: Decimal | str, currency: str) -> Decimal:
    """Convert a stored currency amount into USD using the frozen `fx-v1` table."""
    return _fx_to_usd(Decimal(str(amount).strip()), currency.strip(), cached_fx())


@dataclass(frozen=True)
class Seen:
    """How far the bank has seen the file, and how to show its dates."""

    until: datetime  # file time, exclusive
    offset_days: int
    run_id: str | None

    def shown(self, at: datetime) -> datetime:
        shifted = at + timedelta(days=self.offset_days)
        return (
            shifted.replace(tzinfo=UTC)
            if shifted.tzinfo is None
            else shifted.astimezone(UTC)
        )


def standardize_transaction(
    *,
    txn_id: str,
    at: datetime | str,
    from_account: str,
    to_account: str,
    amount: Decimal | str,
    currency: str,
    payment_format: str,
    s: Seen,
) -> StandardTransaction:
    """Convert any stored transaction row into standardized USD + business-calendar UTC."""
    dt = datetime.fromisoformat(at) if isinstance(at, str) else at
    return StandardTransaction(
        id=str(txn_id),
        at=s.shown(dt),
        from_account=from_account,
        to_account=to_account,
        amount_usd=to_usd(amount, currency),
        format=payment_format,
    )


def shown_alert(alert: Alert, s: Seen) -> Alert:
    """Shift an alert's window and timestamps onto the business calendar (UTC)."""
    return alert.model_copy(
        update={
            "window_start": s.shown(alert.window_start),
            "window_end": s.shown(alert.window_end),
            "opened_at": s.shown(alert.opened_at),
        }
    )


def seen(session: Session) -> Seen:
    run = current_run(session)
    return seen_for(run)


def seen_for(run: BusinessClock | None) -> Seen:
    last: date | None = run.last_day if run is not None else None
    day = (last + timedelta(days=1)) if last is not None else REPLAY_DAYS[0]
    day = min(day, REPLAY_DAYS[-1] + timedelta(days=1))
    return Seen(
        until=datetime.combine(day, time()),
        offset_days=run.offset_days if run is not None else 0,
        run_id=run.run_id if run is not None else None,
    )


@dataclass(frozen=True)
class AlertState:
    max_score: float | None
    open_alerts: int
    locked: bool
    case_ids: list[str]  # newest first


ALERT_STATE_SQL = """
SELECT a.account_id,
       max(a.score) AS max_score,
       count(*) FILTER (WHERE coalesce(c.status, 'open') <> 'decided') AS open_alerts,
       bool_or(coalesce(c.status, 'open') <> 'decided' OR d.outcome = 'RED') AS locked,
       array_agg(c.case_id ORDER BY a.opened_at DESC)
           FILTER (WHERE c.case_id IS NOT NULL) AS case_ids
FROM alert a
LEFT JOIN review_case c ON c.run_id = a.run_id AND c.alert_id = a.alert_id
LEFT JOIN LATERAL (
    SELECT outcome FROM decision
    WHERE decision.case_id = c.case_id
    ORDER BY created_at DESC, decision_id DESC LIMIT 1
) d ON true
WHERE a.run_id = :run {only}
GROUP BY a.account_id
"""


def alert_states(
    session: Session, run_id: str | None, account_ids: list[str] | None = None
) -> dict[str, AlertState]:
    """Each account's alerts in the run; an account with none is absent."""
    if run_id is None:
        return {}
    params: dict[str, Any] = {"run": run_id}
    only = ""
    if account_ids is not None:
        if not account_ids:
            return {}
        only, params["ids"] = "AND a.account_id = ANY(:ids)", account_ids
    rows = session.connection().execute(text(ALERT_STATE_SQL.format(only=only)), params)
    return {
        r.account_id: AlertState(
            max_score=r.max_score,
            open_alerts=int(r.open_alerts),
            locked=bool(r.locked),
            case_ids=list(r.case_ids or []),
        )
        for r in rows
    }


def transactions_of(
    session: Session, account_id: str, until: datetime, limit: int
) -> list[Any]:
    """The account's transactions before `until`, newest first: both index scans, then one
    order (a payment to itself shows once)."""
    return list(
        session.connection().execute(
            text(
                """
                (SELECT * FROM bank_transaction
                 WHERE from_account = :a AND at < :until ORDER BY at DESC LIMIT :n)
                UNION
                (SELECT * FROM bank_transaction
                 WHERE to_account = :a AND at < :until ORDER BY at DESC LIMIT :n)
                ORDER BY at DESC, txn_id DESC LIMIT :n
                """
            ),
            {"a": account_id, "until": until, "n": limit},
        )
    )


def count_transactions(
    session: Session, account_ids: list[str], until: datetime
) -> dict[str, int]:
    if not account_ids:
        return {}
    rows = session.connection().execute(
        text(
            """
            SELECT acc, count(DISTINCT txn_id) AS n FROM (
                SELECT from_account AS acc, txn_id FROM bank_transaction
                WHERE from_account = ANY(:ids) AND at < :until
                UNION ALL
                SELECT to_account, txn_id FROM bank_transaction
                WHERE to_account = ANY(:ids) AND at < :until
            ) t GROUP BY acc
            """
        ),
        {"ids": account_ids, "until": until},
    )
    return {r.acc: int(r.n) for r in rows}


def open_account_for_case(session: Session, case_id: str) -> BankAccount | None:
    """An onboarding approved (by policy or by a reviewer): its applicant gets an account
    (`open_account`). In the caller's transaction; a second call changes nothing."""
    onboarding = session.get(OnboardingSession, case_id)
    if onboarding is None:
        return None
    return open_account(session, onboarding.owner_id)


PROVISIONAL_PREFIX = "ONB/"


def open_account(session: Session, owner_id: uuid.UUID) -> BankAccount:
    """The owner's account: the one they hold, else the lowest free spare, else a new
    provisional `ONB/...` account. Flushed in the caller's transaction.

    Two of the owner's sessions approved at once (two workers, or a worker and a reviewer) both
    try to claim one; `owner_id` is unique, so Postgres holds the second claim until the first
    commits and then refuses it. The second then takes the account the first committed. Both
    callers (`onboarding.finish`, a reviewer's approval) append their audit event first, so
    they hold the audit lock before this wait and cannot wait on each other in a cycle; no
    lock is taken on the owner's row (`erase_me` locks it before session rows)."""
    mine = _account_of(session, owner_id)
    if mine is not None:
        return mine
    try:
        with session.begin_nested():  # a refused claim rolls back only itself
            return _claim_account(session, owner_id)
    except IntegrityError:
        committed = _account_of(session, owner_id)
        if committed is None:
            raise
        return committed


def _account_of(session: Session, owner_id: uuid.UUID) -> BankAccount | None:
    return session.exec(
        select(BankAccount).where(BankAccount.owner_id == owner_id)
    ).first()


def _claim_account(session: Session, owner_id: uuid.UUID) -> BankAccount:
    free = session.exec(
        select(BankAccount)
        .where(col(BankAccount.hold_order).is_not(None))
        .where(col(BankAccount.owner_id).is_(None))
        .order_by(col(BankAccount.hold_order))
        .limit(1)
        .with_for_update(skip_locked=True)
    ).first()
    if free is not None:
        free.owner_id, free.opened_at = owner_id, get_datetime_utc()
        free.hold_order = None
        session.add(free)
        session.flush()
        return free
    acc = BankAccount(
        account_id=f"{PROVISIONAL_PREFIX}{uuid.uuid4().hex[:10].upper()}",
        owner_id=owner_id,
        hold_order=None,
        opened_at=get_datetime_utc(),
    )
    session.add(acc)
    session.flush()
    return acc
