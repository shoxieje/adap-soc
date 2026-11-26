"""Unit tests for transactional job enqueueing (`app.jobs.defer_in_session`)."""

import ast
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import psycopg.errors
import psycopg.rows
import psycopg.types.json
import pytest
from procrastinate.exceptions import AlreadyEnqueued

from app import jobs, replay

QUEUEING_LOCK_INDEX = "procrastinate_jobs_queueing_lock_idx_v1"
APP_API_DIR = Path(__file__).resolve().parents[2] / "app" / "api"


class _QueueingLockViolation(psycopg.errors.UniqueViolation):
    def __init__(self, lock: str) -> None:
        super().__init__(QUEUEING_LOCK_INDEX)
        self._diag = SimpleNamespace(
            constraint_name=QUEUEING_LOCK_INDEX,
            message_detail=f"Key (queueing_lock)=({lock}) already exists.",
        )

    @property
    def diag(self) -> Any:
        return self._diag


class _TxDriverConnection:
    """In-memory psycopg-like connection modelling outer tx + SAVEPOINT semantics."""

    def __init__(self) -> None:
        self.committed: list[dict[str, Any]] = []
        self.staged: list[dict[str, Any]] = []
        self.savepoints: list[int] = []
        self.aborted = False
        self.next_id = 0

    @contextmanager
    def cursor(self, *, row_factory: Any = None) -> Generator[Any]:
        assert row_factory is psycopg.rows.dict_row
        rows: list[dict[str, Any]] = []

        def execute(query: str, params: dict[str, Any]) -> None:
            if self.aborted:
                raise psycopg.errors.InFailedSqlTransaction("aborted")
            assert "procrastinate_defer_jobs_v2" in query
            for queue, task, _prio, lock, qlock, args, _sched, _mode in params["jobs"]:
                payload = (
                    args.obj if isinstance(args, psycopg.types.json.Jsonb) else args
                )
                if qlock is not None and any(
                    j["queueing_lock"] == qlock for j in self.committed + self.staged
                ):
                    self.aborted = True
                    raise _QueueingLockViolation(qlock)
                self.next_id += 1
                self.staged.append(
                    {
                        "id": self.next_id,
                        "queue": queue,
                        "task": task,
                        "lock": lock,
                        "queueing_lock": qlock,
                        "args": payload,
                    }
                )
                rows.append({"id": self.next_id})

        yield SimpleNamespace(execute=execute, fetchall=lambda: list(rows))

    def commit(self) -> None:
        if self.aborted:
            raise psycopg.errors.InFailedSqlTransaction("aborted")
        self.committed.extend(self.staged)
        self.staged.clear()

    def rollback(self) -> None:
        self.staged.clear()
        self.savepoints.clear()
        self.aborted = False


class _FakeSession:
    def __init__(self, driver: _TxDriverConnection) -> None:
        self._driver = driver

    @contextmanager
    def begin_nested(self) -> Generator[None]:
        self._driver.savepoints.append(len(self._driver.staged))
        try:
            yield
        except BaseException:
            del self._driver.staged[self._driver.savepoints.pop() :]
            self._driver.aborted = False
            raise
        self._driver.savepoints.pop()

    def connection(self) -> Any:
        return SimpleNamespace(
            connection=SimpleNamespace(driver_connection=self._driver)
        )


def test_defer_in_session_commits_and_rolls_back_with_the_session() -> None:
    driver = _TxDriverConnection()
    session: Any = _FakeSession(driver)

    job_id = jobs.defer_in_session(
        session,
        jobs.finish_onboarding,
        lock="case-1",
        queueing_lock="case-1",
        case_id="case-1",
    )
    assert job_id == 1 and driver.committed == []
    assert driver.staged == [
        {
            "id": 1,
            "queue": jobs.CHECKS,
            "task": jobs.FINISH_ONBOARDING,
            "lock": "case-1",
            "queueing_lock": "case-1",
            "args": {"case_id": "case-1"},
        }
    ]
    driver.rollback()
    assert driver.committed == [] and driver.staged == []

    job_id2 = jobs.defer_in_session(
        session,
        jobs.finish_onboarding,
        lock="case-1",
        queueing_lock="case-1",
        case_id="case-1",
    )
    assert job_id2 == 2 and driver.committed == []
    driver.commit()
    assert [j["id"] for j in driver.committed] == [2]


def test_queueing_lock_collision_rolls_back_savepoint_without_aborting_outer_tx() -> (
    None
):
    driver = _TxDriverConnection()
    session: Any = _FakeSession(driver)
    kw: dict[str, Any] = {
        "lock": "run-1",
        "queueing_lock": "run-1",
        "run_id": "run-1",
        "day": "2022-09-07",
    }
    jobs.defer_in_session(session, jobs.advance_day, **kw)
    driver.commit()

    with pytest.raises(AlreadyEnqueued):
        jobs.defer_in_session(session, jobs.advance_day, **kw)

    assert driver.aborted is False
    driver.commit()
    assert len(driver.committed) == 1


def test_api_routes_never_open_jobs_app_or_call_defer_directly() -> None:
    offenders: list[str] = []
    for path in sorted(APP_API_DIR.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == "defer":
                    offenders.append(f"{path.name}:{node.lineno}: .defer()")
                if (
                    node.func.attr == "open"
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "jobs_app"
                ):
                    offenders.append(f"{path.name}:{node.lineno}: jobs_app.open()")
    assert offenders == []


class _FakeJobSession:
    def __init__(self, _engine: Any) -> None:
        self.committed = False

    def __enter__(self) -> _FakeJobSession:
        return self

    def __exit__(self, *_: Any) -> None:
        return None

    def commit(self) -> None:
        self.committed = True


@pytest.mark.parametrize("already", [False, True])
def test_advance_day_queues_the_days_investigation_in_its_own_transaction(
    monkeypatch: pytest.MonkeyPatch, already: bool
) -> None:
    deferred: list[dict[str, Any]] = []
    sessions: list[_FakeJobSession] = []

    def fake_session(engine: Any) -> _FakeJobSession:
        s = _FakeJobSession(engine)
        sessions.append(s)
        return s

    def fake_defer(session: Any, task: Any, **kw: Any) -> int:
        assert not session.committed  # inside the replay transaction
        deferred.append({"task": task, **kw})
        return 1

    def no_inline_llm(*_: Any, **__: Any) -> None:
        raise AssertionError("advance_day must not run the investigator itself")

    r = SimpleNamespace(
        frames=None,
        history=None,
        model=None,
        thresholds=None,
        fx=None,
        model_sha256="x",
        baseline=None,
    )
    monkeypatch.setattr(jobs, "_replayer", lambda: r)
    monkeypatch.setattr(jobs, "Session", fake_session)
    monkeypatch.setattr(
        jobs, "advance_to", lambda *_a, **_k: SimpleNamespace(already=already)
    )
    monkeypatch.setattr(jobs, "defer_in_session", fake_defer)
    monkeypatch.setattr(replay, "enrich_day_alerts_with_llm", no_inline_llm)

    jobs.advance_day("replay-1", "2022-09-07")

    assert sessions[0].committed
    if already:
        assert deferred == []
    else:
        assert deferred == [
            {
                "task": jobs.investigate_day,
                "lock": "inv-day:replay-1:2022-09-07",
                "queueing_lock": "inv-day:replay-1:2022-09-07",
                "run_id": "replay-1",
                "day": "2022-09-07",
            }
        ]


def test_stalled_jobs_of_a_dead_worker_are_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    stalled = [SimpleNamespace(id=7), SimpleNamespace(id=9)]
    retried: list[int] = []

    class FakeManager:
        async def get_stalled_jobs(self, **kw: Any) -> list[Any]:
            assert kw == {"seconds_since_heartbeat": jobs.STALLED_AFTER_S}
            return stalled

        async def retry_job(self, job: Any) -> None:
            retried.append(job.id)

    monkeypatch.setattr(jobs.jobs_app, "job_manager", FakeManager())

    asyncio.run(jobs.retry_stalled_jobs.func(0))

    assert retried == [7, 9]
