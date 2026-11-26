"""The AML replay for the admin page: play the next business day, see where the run is, reset.

`POST /admin/clock/advance` enqueues `replay.advance_day` on the monitor worker and returns at
once (a day takes about 10 s); the page polls `GET /admin/clock` until the job is gone and the
day's counts appear. Staff only (reviewer role, D-037). Both writes are idempotent (D-039).
"""

from datetime import date, timedelta
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from procrastinate.exceptions import AlreadyEnqueued
from pydantic import BaseModel
from sqlalchemy import func, text
from sqlmodel import Session, col, select

from app.api.deps import ReviewerUser, SessionDep
from app.api.idempotency import IdempotencyKey, once, request_hash
from app.jobs import advance_day, defer_in_session
from app.models import AlertRow, BusinessClock, DriftReportRow
from app.replay import current_run, start_run
from ekyc.risk.replay.clock import DayKind, day_kind, next_day

router = APIRouter(prefix="/admin/clock", tags=["replay"])

JobState = Literal["queued", "running", "failed"]
_STATES: dict[str, JobState] = {
    "todo": "queued",
    "doing": "running",
    "failed": "failed",
}


class ReplayDay(BaseModel):
    day: date  # the file's date
    business_date: date
    kind: DayKind
    alerts: int
    check_error_alerts: int
    txn_count: int = 0
    score_psi: float | None = None
    drift_flagged: bool = False


class ClockPublic(BaseModel):
    run_id: str | None
    business_date: date | None  # the last day played, on the business calendar
    next_business_date: date | None  # None when every day is played
    next_kind: DayKind | None
    job: (
        JobState | None
    )  # the run's latest advance job, while it is queued, running or failed
    days: list[ReplayDay]


class AdvanceQueued(BaseModel):
    run_id: str
    business_date: date
    kind: DayKind
    job_id: int


class ResetIn(BaseModel):
    business_start: date  # the date the first replay day shows as


def _shown(day: date, run: BusinessClock) -> date:
    return day + timedelta(days=run.offset_days)


def _job(session: Session, run_id: str) -> JobState | None:
    status = (
        session.connection()
        .execute(
            text(
                "SELECT status FROM procrastinate_jobs WHERE lock = :run "
                "ORDER BY id DESC LIMIT 1"
            ).bindparams(run=run_id)
        )
        .scalar()
    )
    return _STATES.get(str(status)) if status is not None else None


def _clock(session: Session, run: BusinessClock | None) -> ClockPublic:
    if run is None:
        return ClockPublic(
            run_id=None,
            business_date=None,
            next_business_date=None,
            next_kind=None,
            job=None,
            days=[],
        )
    counts = session.exec(
        select(
            AlertRow.window_start,
            func.count(),
            func.count().filter(col(AlertRow.flag) == "CHECK_ERROR"),
        )
        .where(AlertRow.run_id == run.run_id)
        .group_by(col(AlertRow.window_start))
    ).all()
    found = {start.date(): (n, errors) for start, n, errors in counts}
    drift_rows = session.exec(
        select(
            DriftReportRow.window_start,
            DriftReportRow.txn_count,
            DriftReportRow.score_psi,
            DriftReportRow.flagged,
        ).where(DriftReportRow.run_id == run.run_id)
    ).all()
    drift_by_day = {
        start.date(): (int(txns), psi, bool(flagged))
        for start, txns, psi, flagged in drift_rows
    }
    played = [] if run.last_day is None else _played_days(run.last_day)
    nxt = next_day(run.last_day)
    return ClockPublic(
        run_id=run.run_id,
        business_date=_shown(run.last_day, run) if run.last_day else None,
        next_business_date=_shown(nxt, run) if nxt else None,
        next_kind=day_kind(nxt) if nxt else None,
        job=_job(session, run.run_id),
        days=[
            ReplayDay(
                day=d,
                business_date=_shown(d, run),
                kind=day_kind(d),
                alerts=found.get(d, (0, 0))[0],
                check_error_alerts=found.get(d, (0, 0))[1],
                txn_count=drift_by_day.get(d, (0, None, False))[0],
                score_psi=drift_by_day.get(d, (0, None, False))[1],
                drift_flagged=drift_by_day.get(d, (0, None, False))[2],
            )
            for d in played
        ],
    )


def read_clock_state(session: Session) -> ClockPublic:
    return _clock(session, current_run(session))


def _played_days(last: date) -> list[date]:
    days, d = [], next_day(None)
    while d is not None and d <= last:
        days.append(d)
        d = next_day(d)
    return days


@router.get("", response_model=ClockPublic)
def read_clock(session: SessionDep, _: ReviewerUser) -> Any:
    return _clock(session, current_run(session))


@router.post("/advance", response_model=AdvanceQueued)
def advance(session: SessionDep, reviewer: ReviewerUser, key: IdempotencyKey) -> Any:
    """Enqueue the current run's next day. 409 NO_RUN before a reset, REPLAY_DONE after the
    last day, ADVANCE_IN_PROGRESS while the run's previous day is still queued."""

    def work() -> AdvanceQueued:
        run = current_run(session)
        if run is None:
            raise HTTPException(status_code=409, detail={"code": "NO_RUN"})
        day = next_day(run.last_day)
        if day is None:
            raise HTTPException(status_code=409, detail={"code": "REPLAY_DONE"})
        try:
            job_id = defer_in_session(
                session,
                advance_day,
                lock=run.run_id,
                queueing_lock=run.run_id,
                run_id=run.run_id,
                day=day.isoformat(),
            )
        except AlreadyEnqueued:
            raise HTTPException(
                status_code=409, detail={"code": "ADVANCE_IN_PROGRESS"}
            ) from None
        return AdvanceQueued(
            run_id=run.run_id,
            business_date=_shown(day, run),
            kind=day_kind(day),
            job_id=job_id,
        )

    return once(
        session,
        owner_id=reviewer.id,
        scope="replay.advance",
        key=key,
        request=request_hash(),
        work=work,
    )


@router.post("/reset", response_model=ClockPublic)
def reset(
    body: ResetIn, session: SessionDep, reviewer: ReviewerUser, key: IdempotencyKey
) -> Any:
    """Start a new run whose first replay day shows as `business_start`. The old run's
    alerts stay, under its own run id."""
    return once(
        session,
        owner_id=reviewer.id,
        scope="replay.reset",
        key=key,
        request=request_hash(body.business_start.isoformat()),
        work=lambda: _clock(session, start_run(session, body.business_start)),
    )
