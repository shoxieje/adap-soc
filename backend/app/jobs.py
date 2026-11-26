"""Background jobs on Postgres (Procrastinate): the api enqueues, a worker runs them.

Jobs are rows in the `procrastinate_*` tables (created by an Alembic migration), taken with
`SKIP LOCKED`. Every enqueue runs through `defer_in_session()` on the caller's SQLModel
session and transaction, so a job commits or rolls back with the change that asked for it. A
job's `lock` runs at most one job per key at a time; its `queueing_lock` refuses a second
queued job for the same key, so a double click enqueues one day.

Jobs that exist:

- `replay.advance_day(run_id, day)`, queue `monitor`: plays one AML replay day
  (`app.replay.advance_to`) and commits it. Locked per run.
- `onboarding.finish(case_id)`, queue `checks`: runs checks #1-#10 and policy on a submitted
  session (`app.onboarding.finish`) without holding a row lock while checks or the planner run.
  Each `CheckRun` (with its card fields or face embedding and `pg_notify`) commits in its own
  short transaction as soon as that check returns, and the graph resumes from its Postgres
  checkpoint (`thread = case id`) on retry. Only the final short transaction locks the
  `OnboardingSession` row `FOR UPDATE`, re-checks `submitted`, and commits the decision, review
  case, audit event and new status; then the reviewer explainer runs without a database
  transaction and saves its summary in another short transaction. Locked per case, so the
  graph's checkpoint has one writer.
- `privacy.retention_erase(timestamp)`, queue `checks` (daily): erases identity data for
  abandoned and rejected onboarding sessions past retention (`app.privacy.run_retention`).

Run a worker with `python -m app.worker monitor` or `checks`. The api only enqueues and never
loads a model.
"""

from datetime import date
from functools import cache
from typing import Any

from procrastinate import App, PsycopgConnector, RetryStrategy
from procrastinate.tasks import Task
from procrastinate.types import JSONValue
from sqlmodel import Session

from app import onboarding, privacy
from app.core.config import settings
from app.core.db import engine
from app.replay import Replayer, advance_to, load_replayer
from app.traces import record_trace
from ekyc.trace import trace_scope

MONITOR = "monitor"
CHECKS = "checks"
ADVANCE_DAY = "replay.advance_day"
FINISH_ONBOARDING = "onboarding.finish"
RETENTION_ERASE = "privacy.retention_erase"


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
        advance_to(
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
        session.commit()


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
    # its own trace: the run's trace closed with `finish`, and this LLM call is billed too
    with trace_scope(), record_trace("review.explanation", subject_id=case_id):
        summary = onboarding.render_review_explanation(explanation)
    with Session(engine) as session:
        onboarding.save_review_explanation(session, case_id, summary)
        session.commit()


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
