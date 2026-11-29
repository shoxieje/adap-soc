"""Background jobs on Postgres (Procrastinate): the api enqueues, a worker runs them.

Jobs are rows in the `procrastinate_*` tables (created by an Alembic migration), taken with
`SKIP LOCKED`. Every enqueue runs through `defer_in_session()` on the caller's SQLModel
session and transaction, so a job commits or rolls back with the change that asked for it. A
job's `lock` runs at most one job per key at a time; its `queueing_lock` refuses a second
queued job for the same key, so a double click enqueues one day.

Jobs that exist:

- `replay.advance_day(run_id, day)`, queue `monitor`: plays one AML replay day
  (`app.replay.advance_to`) and, in the same transaction, queues that day's
  `investigator.run_day`. Locked per run.
- `investigator.run_day(run_id, day)`, queue `monitor`: the LLM investigator on the day's
  alerts, onboarded customers first, then by score, up to 8
  (`app.replay.enrich_day_alerts_with_llm`); alerts that already have an LLM note are skipped,
  so a retry or a second job adds nothing. Its own lock (`inv-day:<run>:<day>`), so a failure
  here never fails the replayed day. A no-op with the LLM off.
- `investigator.run_case(case_id)`, queue `monitor`: a reviewer's (re-)run of the
  investigator on one alert case. Locked per case.
- `bank.populate(run_id, replace)`, queue `monitor`: loads the IBM AML file into the demo bank
  (`app.demo_bank.populate_bank`), binding onboarded customers to dataset accounts, and
  records its progress in `bank_ingest_run`. One at a time.
- `onboarding.finish(case_id)`, queue `checks`: runs checks #1-#10 and policy on a submitted
  session (`app.onboarding.finish`) without holding a row lock while checks or the planner run.
  Each `CheckRun` (with its card fields and `pg_notify`) commits in its own short transaction
  as soon as that check returns (#9 enrols the face in its own, under the face-index lock), and the graph resumes from its Postgres
  checkpoint (`thread = case id`) on retry. Only the final short transaction locks the
  `OnboardingSession` row `FOR UPDATE`, re-checks `submitted`, and commits the decision, review
  case, audit event and new status; then the reviewer explainer runs without a database
  transaction and saves its summary in another short transaction. Locked per case, so the
  graph's checkpoint has one writer.
- `privacy.retention_erase(timestamp)`, queue `checks` (daily): erases identity data for
  abandoned and rejected onboarding sessions past retention (`app.privacy.run_retention`).
- `jobs.retry_stalled(timestamp)`, queue `checks` (every minute): puts back to `todo` the
  `doing` jobs of a worker that stopped sending heartbeats (killed mid-job), on any queue.

Run a worker with `python -m app.worker monitor` or `checks`. The api only enqueues and never
loads a model.
"""

import os
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

from procrastinate import App, PsycopgConnector, RetryStrategy
from procrastinate.tasks import Task
from procrastinate.types import JSONValue
from sqlmodel import Session

from app import demo_bank, onboarding, privacy, replay
from app.core.config import settings
from app.core.db import engine
from app.replay import DATA_ENV, Replayer, advance_to, load_replayer
from ekyc.risk.aml.split import SOURCE

MONITOR = "monitor"
CHECKS = "checks"
ADVANCE_DAY = "replay.advance_day"
POPULATE_BANK = "bank.populate"
INVESTIGATE_ALERT = "investigator.run_case"
INVESTIGATE_DAY = "investigator.run_day"
FINISH_ONBOARDING = "onboarding.finish"
RETENTION_ERASE = "privacy.retention_erase"
RETRY_STALLED = "jobs.retry_stalled"
STALLED_AFTER_S = 60  # no worker heartbeat for this long: the worker is gone


def _conninfo() -> str:
    return str(settings.DATABASE_URL).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )


jobs_app = App(connector=PsycopgConnector(conninfo=_conninfo()))


def defer_in_session(
    session: Session,
    task: Task[Any, Any, Any],
    *,
    lock: str | None = None,
    queueing_lock: str | None = None,
    **kwargs: JSONValue,
) -> int:
    """Defer `task` on `session`'s active connection and transaction.

    The job row (and Postgres NOTIFY) commits or rolls back with `session`.
    Wrapped in a SAVEPOINT so a queueing-lock collision (`AlreadyEnqueued`)
    does not abort the surrounding transaction.
    """
    with session.begin_nested():
        conn = session.connection().connection.driver_connection
        if conn is None:
            raise RuntimeError("Session has no active driver connection")
        return task.configure(
            lock=lock,
            queueing_lock=queueing_lock,
            connection=conn,
        ).defer(**kwargs)


@cache
def _replayer() -> Replayer:
    """Loaded once per worker process: the pinned #12 model, the thresholds, the FX table, the
    drift baseline and the day frames (the parts stay in memory after their first day)."""
    return load_replayer()


@jobs_app.task(name=ADVANCE_DAY, queue=MONITOR)
def advance_day(run_id: str, day: str) -> None:
    r = _replayer()
    with Session(engine) as session:
        played = advance_to(
            session,
            run_id,
            date.fromisoformat(day),
            frames=r.frames,
            history=r.history,
            model=r.model,
            thresholds=r.thresholds,
            fx=r.fx,
            model_sha256=r.model_sha256,
            baseline=r.baseline,
        )
        if not played.already:
            lock = f"inv-day:{run_id}:{day}"
            defer_in_session(
                session,
                investigate_day,
                lock=lock,
                queueing_lock=lock,
                run_id=run_id,
                day=day,
            )
        session.commit()


@jobs_app.task(name=INVESTIGATE_DAY, queue=MONITOR)
def investigate_day(run_id: str, day: str) -> None:
    replay.enrich_day_alerts_with_llm(run_id, date.fromisoformat(day))


@jobs_app.task(name=INVESTIGATE_ALERT, queue=MONITOR)
def investigate_alert_job(case_id: str) -> None:
    with Session(engine) as session:
        replay.investigate_alert_with_llm(session, case_id)


@jobs_app.task(name=POPULATE_BANK, queue=MONITOR)
def populate_bank_job(run_id: str, replace: bool = False) -> None:
    source = Path(os.environ.get(DATA_ENV) or SOURCE.parent) / SOURCE.name
    demo_bank.populate_bank(source, replace=replace, run_id=run_id)


@jobs_app.task(
    name=FINISH_ONBOARDING,
    queue=CHECKS,
    retry=RetryStrategy(max_attempts=5, wait=1),
)
def finish_onboarding(case_id: str) -> None:
    onboarding.finish(case_id)
    with Session(engine) as session:
        explanation = onboarding.pending_review_explanation(session, case_id)
    if explanation is None:
        return
    summary = onboarding.render_review_explanation(explanation)
    with Session(engine) as session:
        onboarding.save_review_explanation(session, case_id, summary)
        session.commit()


@jobs_app.periodic(cron="* * * * *")
@jobs_app.task(
    name=RETRY_STALLED,
    queue=CHECKS,
    lock=RETRY_STALLED,
    queueing_lock=RETRY_STALLED,
)
async def retry_stalled_jobs(timestamp: int) -> None:
    """A worker killed mid-job leaves its job `doing` for good; once that worker has sent no
    heartbeat for `STALLED_AFTER_S`, the job goes back to `todo`. Every job here is safe to
    run again: a played day and a decided case are skipped, and a bank load is one
    transaction."""
    _ = timestamp
    manager = jobs_app.job_manager
    for job in await manager.get_stalled_jobs(seconds_since_heartbeat=STALLED_AFTER_S):
        await manager.retry_job(job)


@jobs_app.periodic(cron="0 3 * * *")
@jobs_app.task(
    name=RETENTION_ERASE,
    queue=CHECKS,
    lock=RETENTION_ERASE,
    queueing_lock=RETENTION_ERASE,
)
def retention_erase(timestamp: int) -> None:
    _ = timestamp
    with Session(engine) as session:
        privacy.run_retention(session)
