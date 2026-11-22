"""Background jobs on Postgres (Procrastinate): the api enqueues, a worker runs them.

Jobs are rows in the `procrastinate_*` tables (created by an Alembic migration), taken with
`SKIP LOCKED`. A job's `lock` runs at most one job per key at a time; its `queueing_lock`
refuses a second queued job for the same key, so a double click enqueues one day.

Jobs that exist:

- `replay.advance_day(run_id, day)`, queue `monitor`: plays one AML replay day
  (`app.replay.advance_to`) and commits it. Locked per run.

Run a worker with `python -m app.worker monitor`. The api only enqueues and never loads a model.
"""

from datetime import date
from functools import cache

from procrastinate import App, PsycopgConnector
from sqlmodel import Session

from app.core.config import settings
from app.core.db import engine
from app.replay import Replayer, advance_to, load_replayer

MONITOR = "monitor"
ADVANCE_DAY = "replay.advance_day"


def _conninfo() -> str:
    return str(settings.DATABASE_URL).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )


jobs_app = App(connector=PsycopgConnector(conninfo=_conninfo()))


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
            model=r.model,
            thresholds=r.thresholds,
            fx=r.fx,
            model_sha256=r.model_sha256,
            baseline=r.baseline,
        )
        session.commit()
