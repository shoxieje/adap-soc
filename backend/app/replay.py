"""The AML replay as the app runs it: one data day per step, through #12 and T1, into the
alert table, on a business calendar (`business_clock`).

`advance_to` is the only code that plays a day. It locks the run's clock row, plays the day
after the last one, stores its alerts through `SqlAlertStore` and moves the clock, all in the
caller's transaction: a crash leaves nothing half written, and the same (run, day) again finds
the day already played and changes nothing. A day out of order is refused.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

import pandas as pd
from sqlalchemy import func, update
from sqlmodel import Session, col, select

from app.alert_store import SqlAlertStore
from app.models import AlertRow, BusinessClock, get_datetime_utc
from ekyc.contracts.check import CheckResult
from ekyc.contracts.thresholds import Thresholds
from ekyc.risk.aml.model import AmlModel
from ekyc.risk.replay.clock import DayKind, day_kind, next_day, offset_days
from ekyc.service import replay_aml_windows


class ReplayError(ValueError):
    """The day asked for is not the next day of the run."""


@dataclass(frozen=True)
class DayReplayed:
    run_id: str
    day: date  # the file's date
    business_date: date  # the date the screens show
    kind: DayKind
    alerts: int
    check_error_alerts: int
    model_version: str
    already: bool  # played before: nothing changed


def start_run(session: Session, business_start: date) -> BusinessClock:
    """A new current run whose first replay day shows as `business_start`."""
    session.exec(
        update(BusinessClock)
        .where(col(BusinessClock.is_current))
        .values(is_current=False)
    )
    run = BusinessClock(
        run_id=f"replay-{uuid.uuid4().hex[:12]}",
        offset_days=offset_days(business_start),
        is_current=True,
    )
    session.add(run)
    session.flush()
    return run


def current_run(session: Session) -> BusinessClock | None:
    return session.exec(
        select(BusinessClock).where(col(BusinessClock.is_current))
    ).first()


def advance_to(
    session: Session,
    run_id: str,
    day: date,
    *,
    frames: Callable[[date], pd.DataFrame],
    model: AmlModel | CheckResult,
    thresholds: Thresholds,
    fx: dict[str, Decimal],
) -> DayReplayed:
    """Play `day` for the run, unless it was played already. The caller commits."""
    clock = session.exec(
        select(BusinessClock)
        .where(BusinessClock.run_id == run_id)
        .with_for_update(key_share=False)
    ).one()
    already = clock.last_day is not None and clock.last_day >= day
    if not already:
        if next_day(clock.last_day) != day:
            raise ReplayError(
                f"{run_id}: the next day is {next_day(clock.last_day)}, not {day}"
            )
        replay_aml_windows(
            frames(day),
            model=model,
            thresholds=thresholds,
            fx=fx,
            store=SqlAlertStore(session, run_id=run_id),
        )
        clock.last_day, clock.advanced_at = day, get_datetime_utc()
        session.add(clock)
        session.flush()
    start = pd.Timestamp(day).to_pydatetime()
    total, errors = session.exec(
        select(
            func.count(),
            func.count().filter(col(AlertRow.flag) == "CHECK_ERROR"),
        ).where(AlertRow.run_id == run_id, AlertRow.window_start == start)
    ).one()
    return DayReplayed(
        run_id=run_id,
        day=day,
        business_date=day + timedelta(days=clock.offset_days),
        kind=day_kind(day),
        alerts=total,
        check_error_alerts=errors,
        model_version=model.model_version
        if isinstance(model, AmlModel)
        else "unavailable",
        already=already,
    )
