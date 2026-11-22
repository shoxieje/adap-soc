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

from app.alert_store import SqlAlertStore
from app.models import AlertRow, BusinessClock, DriftReportRow, get_datetime_utc
from app.stores.audit import SqlAuditLog
from app.stores.cases import SqlCaseStore
from ekyc.contracts.check import CheckResult
from ekyc.contracts.thresholds import Thresholds
from ekyc.policy.thresholds import load_thresholds
from ekyc.risk.aml.fx import load_fx
from ekyc.risk.aml.model import AmlModel
from ekyc.risk.aml.split import SOURCE
from ekyc.risk.drift.psi import build_bin_profile, compute_drift_from_profile
from ekyc.risk.replay.clock import DayKind, day_kind, next_day, offset_days
from ekyc.risk.replay.config import load_c1, load_model
from ekyc.risk.replay.prepare import DayFrames
from ekyc.service.monitoring import c1_thresholds, replay_aml_windows
from ekyc.trace import trace_scope
from ekyc.weights import weights_dir

DATA_ENV = "IBM_AML_DIR"  # the folder holding HI-Small_Trans.csv, as the replay command reads it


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


def load_replayer() -> Replayer:
    """The active `aml-1` pin and C1 threshold (`ekyc/models.yaml`), the model from
    `weights_dir()`, the IBM file from `$IBM_AML_DIR` (default `data/raw/ibm-aml`). A missing
    model is not an error here: the day then opens CHECK_ERROR alerts, as T1 says."""
    c1 = load_c1()
    th = c1_thresholds(load_thresholds(), c1)
    folder = Path(os.environ.get(DATA_ENV) or SOURCE.parent)
    return Replayer(
        frames=DayFrames(folder / SOURCE.name),
        model=load_model(c1, weights_dir(), th.checks["aml"]),
        thresholds=th,
        fx=load_fx(),
        model_sha256=c1.model_sha256,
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
    model: AmlModel | CheckResult,
    thresholds: Thresholds,
    fx: dict[str, Decimal],
    model_sha256: str | None = None,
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
        with trace_scope() as trace_id:
            day_df = frames(day)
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
                ),
                on_scored=_capture_scores if isinstance(model, AmlModel) else None,
            )
            cases = SqlCaseStore(session)
            opened_at = get_datetime_utc()
            cases_opened = sum(
                1
                for alert in opened
                if cases.open_for_alert(
                    run_id=run_id, alert_id=alert.alert_id, opened_at=opened_at
                )[1]
            )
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
                day=day,
                day_start=day_start,
                txn_count=txn_count,
                alert_count=day_total,
                scored_batches=scored_batches,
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


def _record_drift(
    session: Session,
    *,
    run_id: str,
    day: date,
    day_start: datetime,
    txn_count: int,
    alert_count: int,
    scored_batches: list[tuple[pd.DataFrame, npt.NDArray[np.float64]]],
) -> DriftReportRow:
    if scored_batches:
        if len(scored_batches) == 1:
            x_day, scores_day = scored_batches[0]
        else:
            x_day = pd.concat([x for x, _ in scored_batches], axis=0)
            scores_day = np.concatenate([s for _, s in scored_batches])
    else:
        x_day = None
        scores_day = np.empty(0, dtype="float64")

    baseline = session.exec(
        select(DriftReportRow)
        .where(DriftReportRow.run_id == run_id)
        .order_by(col(DriftReportRow.window_start).asc())
        .limit(1)
    ).first()

    alert_rate = alert_count / txn_count if txn_count > 0 else 0.0
    if baseline is None:
        bin_profile: dict[str, Any] = (
            build_bin_profile(scores_day, x_day) if scored_batches else {}
        )
        baseline_day = day
        score_psi = 0.0
        feature_psi: dict[str, float] = dict.fromkeys(
            bin_profile.get("features", {}), 0.0
        )
        flagged = False
    else:
        baseline_day = baseline.window_start.date()
        bin_profile = {}
        if baseline.bin_profile and scored_batches:
            summary = compute_drift_from_profile(
                baseline.bin_profile,
                current_scores=scores_day,
                current_features=x_day,
                alert_count=alert_count,
                txn_count=txn_count,
            )
            score_psi = summary.score_psi
            feature_psi = summary.feature_psi
            flagged = summary.flagged
        else:
            score_psi = 0.0
            feature_psi = {}
            flagged = False

    row = DriftReportRow(
        run_id=run_id,
        window_start=day_start,
        window_end=day_start + timedelta(days=1),
        txn_count=txn_count,
        alert_count=alert_count,
        alert_rate=alert_rate,
        score_psi=score_psi,
        feature_psi=feature_psi,
        flagged=flagged,
        baseline_day=baseline_day,
        bin_profile=bin_profile,
    )
    session.add(row)
    session.flush()
    return row
