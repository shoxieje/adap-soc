"""The AML replay as the app runs it: one data day per step, through #12 and T1, into the
alert table, on a business calendar (`business_clock`).

`advance_to` is the only code that plays a day. It locks the run's clock row, plays the day
after the last one, stores its alerts through `SqlAlertStore` and moves the clock, all in the
caller's transaction: a crash leaves nothing half written, and the same (run, day) again finds
the day already played and changes nothing. A day out of order is refused.
"""

import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd
from sqlalchemy import func, update
from sqlmodel import Session, col, select

from app.alert_store import SqlAlertStore, build_transaction_lookup
from app.models import AlertRow, BusinessClock, DriftReportRow, get_datetime_utc
from app.stores.audit import SqlAuditLog
from app.stores.cases import SqlCaseStore, SqlInvestigationNoteStore
from app.traces import record_trace
from ekyc.agent.investigator import InvestigationTools, investigate
from ekyc.contracts.alert import Alert
from ekyc.contracts.check import CheckResult
from ekyc.contracts.finance import FinanceWindow
from ekyc.contracts.thresholds import Thresholds
from ekyc.contracts.transaction import Transaction
from ekyc.policy.thresholds import load_thresholds
from ekyc.risk.aml.fx import load_fx
from ekyc.risk.aml.model import AmlModel
from ekyc.risk.aml.reasons import reasons
from ekyc.risk.aml.split import SOURCE
from ekyc.risk.drift.psi import compute_drift_from_profile
from ekyc.risk.replay.clock import (
    REPLAY_DAYS,
    DayKind,
    day_kind,
    next_day,
    offset_days,
)
from ekyc.risk.replay.config import load_c1, load_model
from ekyc.risk.replay.prepare import CACHE_DIR, DayFrames, load_part
from ekyc.risk.tools.finance import account_summary, amount_totals, related_accounts
from ekyc.service.monitoring import c1_thresholds, drift_baseline, replay_aml_windows
from ekyc.trace import trace_scope
from ekyc.weights import weights_dir

DATA_ENV = "IBM_AML_DIR"  # the folder holding HI-Small_Trans.csv, as the replay command reads it
# the drift reference: the last 3 train days before the first replay day (4-6 Sep). Not the
# graph lookback (D-042 is 1 day): 3 days measured stable (PSI 0.001 on 7-8 Sep), while 6 days
# pull in the file's unusual first days (PSI 0.15). A multi-day model's reference days get
# their own history before them, as replayed days do.
BASELINE_DAYS = 3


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


@dataclass(frozen=True)
class Replayer:
    """What playing a day needs besides the database, loaded once per worker."""

    frames: Callable[[date], pd.DataFrame]
    model: AmlModel | CheckResult  # the `error` result when the pinned model is missing
    thresholds: Thresholds
    fx: dict[str, Decimal]
    model_sha256: str | None = None
    baseline: dict[str, Any] | None = None  # `drift_baseline`; None without a model
    # the days before a day, for a multi-day model (`DayFrames.history`)
    history: Callable[[date, int], pd.DataFrame | None] | None = None


def load_replayer() -> Replayer:
    """The active `aml-1` pin and C1 threshold (`ekyc/models.yaml`), the model from
    `weights_dir()`, the IBM file from `$IBM_AML_DIR` (default `data/raw/ibm-aml`). A missing
    model is not an error here: the day then opens CHECK_ERROR alerts, as T1 says."""
    c1 = load_c1()
    th = c1_thresholds(load_thresholds(), c1)
    source = Path(os.environ.get(DATA_ENV) or SOURCE.parent) / SOURCE.name
    model = load_model(c1, weights_dir(), th.checks["aml"])
    fx = load_fx()
    baseline = None
    if isinstance(model, AmlModel):
        train = load_part(source, "train", cache_dir=CACHE_DIR).df
        first = pd.Timestamp(REPLAY_DAYS[0] - timedelta(days=BASELINE_DAYS))
        before = first - pd.Timedelta(days=(model.lookback_days or 1) - 1)
        baseline = drift_baseline(
            train[train["at"] >= before], model, fx, first=first.to_pydatetime()
        )
    frames = DayFrames(source)
    return Replayer(
        frames=frames,
        history=frames.history,
        model=model,
        thresholds=th,
        fx=fx,
        model_sha256=c1.model_sha256,
        baseline=baseline,
    )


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
    history: Callable[[date, int], pd.DataFrame | None] | None = None,
    model: AmlModel | CheckResult,
    thresholds: Thresholds,
    fx: dict[str, Decimal],
    model_sha256: str | None = None,
    baseline: dict[str, Any] | None = None,
) -> DayReplayed:
    """Play `day` for the run, unless it was played already. The caller commits."""
    clock = session.exec(
        select(BusinessClock)
        .where(BusinessClock.run_id == run_id)
        .with_for_update(key_share=False)
    ).one()
    already = clock.last_day is not None and clock.last_day >= day
    model_version = (
        model.model_version if isinstance(model, AmlModel) else "unavailable"
    )
    if not already:
        if next_day(clock.last_day) != day:
            raise ReplayError(
                f"{run_id}: the next day is {next_day(clock.last_day)}, not {day}"
            )
        with (
            trace_scope() as trace_id,
            record_trace("replay.day", subject_id=day.isoformat()) as trace_obs,
        ):
            day_df = frames(day)
            days_before = (
                model.lookback_days - 1
                if isinstance(model, AmlModel) and model.lookback_days
                else 0
            )
            before = history(day, days_before) if history and days_before else None
            txn_count = int(len(day_df))
            scored_batches: list[tuple[pd.DataFrame, npt.NDArray[np.float64]]] = []

            def _capture_scores(
                x_win: pd.DataFrame, raw_scores: npt.NDArray[np.float64]
            ) -> None:
                scored_batches.append((x_win, raw_scores))

            opened = replay_aml_windows(
                day_df,
                model=model,
                thresholds=thresholds,
                fx=fx,
                store=SqlAlertStore(
                    session,
                    run_id=run_id,
                    model_version=model_version,
                    model_sha256=model_sha256,
                    trace_id=trace_id,
                    transactions_for=build_transaction_lookup(day_df),
                ),
                on_scored=_capture_scores if isinstance(model, AmlModel) else None,
                history=before,
            )
            trace_obs.note(alerts=len(opened))
            cases = SqlCaseStore(session)
            opened_at = get_datetime_utc()
            cases_opened = sum(
                1
                for alert in opened
                if cases.open_for_alert(
                    run_id=run_id, alert_id=alert.alert_id, opened_at=opened_at
                )[1]
            )
            _investigate(session, run_id, opened, day_df)
            clock.last_day, clock.advanced_at = day, get_datetime_utc()
            session.add(clock)
            session.flush()
            day_start = pd.Timestamp(day).to_pydatetime()
            day_total, day_errors = session.exec(
                select(
                    func.count(),
                    func.count().filter(col(AlertRow.flag) == "CHECK_ERROR"),
                ).where(AlertRow.run_id == run_id, AlertRow.window_start == day_start)
            ).one()
            _record_drift(
                session,
                run_id=run_id,
                day_start=day_start,
                txn_count=txn_count,
                alert_count=day_total,
                scored=scored_batches,
                baseline=baseline,
            )
            SqlAuditLog(session).append(
                actor="system:replay",
                event_type="replay.day_advanced",
                payload={
                    "run_id": run_id,
                    "day": day.isoformat(),
                    "business_date": (
                        day + timedelta(days=clock.offset_days)
                    ).isoformat(),
                    "kind": day_kind(day),
                    "alerts": day_total,
                    "check_error_alerts": day_errors,
                    "cases_opened": cases_opened,
                    "model_version": model_version,
                },
                trace_id=trace_id,
            )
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
        model_version=model_version,
        already=already,
    )


INVESTIGATION_TOOLS = InvestigationTools(
    window=FinanceWindow,
    account_summary=account_summary,
    amount_totals=amount_totals,
    related_accounts=related_accounts,
    reasons=reasons,
)


def _transactions(rows: pd.DataFrame) -> list[Transaction]:
    """Day-frame rows as `Transaction`s; amounts are the file's text, so `Decimal` is exact."""
    return [
        Transaction(
            txn_id=str(r["txn_id"]),
            at=r["at"].to_pydatetime(),
            from_account=str(r["from_account"]),
            to_account=str(r["to_account"]),
            amount_paid=Decimal(str(r["amount_paid"])),
            payment_currency=str(r["payment_currency"]),
            amount_received=Decimal(str(r["amount_received"])),
            receiving_currency=str(r["receiving_currency"]),
            payment_format=str(r["payment_format"]),
        )
        for r in rows.to_dict("records")
    ]


def _investigate(
    session: Session, run_id: str, opened: list[Alert], day_df: pd.DataFrame
) -> None:
    """One investigator note per alert opened today, from the day's rows, stored with the run.

    The note's rows are the alert account's own and its direct counterparties', so the
    relationship tool can follow paths one hop beyond (agent/investigator/README.md). `as_of`
    is the window's close on the file's timeline (D-040), when the alert opens.
    """
    if not opened:
        return
    notes = SqlInvestigationNoteStore(session)
    rows = session.exec(
        select(AlertRow).where(
            AlertRow.run_id == run_id,
            col(AlertRow.alert_id).in_([a.alert_id for a in opened]),
        )
    ).all()
    explanations = {r.alert_id: r.to_explanation() for r in rows}
    sent = day_df.groupby("from_account", observed=True).indices
    received = day_df.groupby("to_account", observed=True).indices
    empty = np.empty(0, dtype=np.int64)

    def touching(account: str) -> npt.NDArray[np.int64]:
        return np.concatenate([sent.get(account, empty), received.get(account, empty)])

    for alert in opened:
        own = touching(alert.account_id)
        peers = set(day_df["to_account"].iloc[own]) | set(
            day_df["from_account"].iloc[own]
        )
        idx = np.unique(np.concatenate([own, *(touching(p) for p in peers)]))
        note, _ = investigate(
            alert,
            explanations.get(alert.alert_id),
            _transactions(day_df.iloc[idx]),
            max(alert.window_end, alert.opened_at),
            tools=INVESTIGATION_TOOLS,
        )
        notes.add(note, run_id=run_id)


def _record_drift(
    session: Session,
    *,
    run_id: str,
    day_start: datetime,
    txn_count: int,
    alert_count: int,
    scored: list[tuple[pd.DataFrame, npt.NDArray[np.float64]]],
    baseline: dict[str, Any] | None,
) -> None:
    """The day's drift report: PSI against `baseline`, or none when #12 did not score."""
    drift = None
    if baseline is not None and scored:
        drift = compute_drift_from_profile(
            baseline,
            current_scores=np.concatenate([s for _, s in scored]),
            current_features=pd.concat([x for x, _ in scored], axis=0),
            alert_count=alert_count,
            txn_count=txn_count,
        )
    session.add(
        DriftReportRow(
            run_id=run_id,
            window_start=day_start,
            window_end=day_start + timedelta(days=1),
            txn_count=txn_count,
            alert_count=alert_count,
            alert_rate=alert_count / txn_count if txn_count else 0.0,
            score_psi=drift.score_psi if drift else None,
            feature_psi=drift.feature_psi if drift else {},
            flagged=drift.flagged if drift else False,
        )
    )
    session.flush()
