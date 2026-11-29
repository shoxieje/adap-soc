"""The replay routes and the monitor worker: reset, enqueue a day, run it, read the clock.

The worker runs in the test (`run_worker(wait=False)` stops when the queue is empty), on
synthetic transactions and the small `hot` model of the window tests.
"""

import uuid
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session, col, select

from app import jobs
from app.api.routes import replay as replay_routes
from app.core.config import settings
from app.core.db import engine
from app.models import BusinessClock, ReviewCase, Trace
from app.replay import Replayer
from ekyc.policy.thresholds import load_thresholds
from ekyc.risk.replay.config import C1Config
from ekyc.risk.replay.prepare import DayFrames
from ekyc.service.monitoring import c1_thresholds
from tests.unit.test_aml_replay_window import FX, _model
from tests.unit.test_replay_cli import THRESHOLD, _csv

API = f"{settings.API_V1_STR}/admin/clock"


@pytest.fixture(autouse=True)
def synthetic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    model, sha = _model(tmp_path / "weights", hot=True)
    replayer = Replayer(
        frames=DayFrames(
            _csv(tmp_path / "data", days=(7, 8, 9, 10)) / "HI-Small_Trans.csv",
            cache_dir=None,
            split=False,
        ),
        model=model,
        thresholds=c1_thresholds(
            load_thresholds(), C1Config("aml-1/r01", sha, THRESHOLD)
        ),
        fx=FX,
    )
    monkeypatch.setattr(jobs, "_replayer", lambda: replayer)


def _post(
    client: TestClient,
    path: str,
    headers: dict[str, str],
    key: str | None = None,
    **kw: Any,
) -> Any:
    return client.post(
        f"{API}{path}",
        headers={**headers, "Idempotency-Key": key or uuid.uuid4().hex},
        **kw,
    )


def _work() -> None:
    jobs.jobs_app.run_worker(queues=[jobs.MONITOR], wait=False)


def _count_replay_jobs(run_id: str) -> int:
    with Session(engine) as other:
        return int(
            other.connection()
            .execute(
                text(
                    "SELECT count(*) FROM procrastinate_jobs "
                    "WHERE task_name = :task AND lock = :lock"
                ).bindparams(task=jobs.ADVANCE_DAY, lock=run_id)
            )
            .scalar_one()
        )


def test_a_reset_then_each_click_plays_the_next_business_day(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    h = superuser_token_headers
    r = _post(client, "/reset", h, json={"business_start": "2026-12-23"})
    assert r.status_code == 200
    assert r.json()["next_business_date"] == "2026-12-23"
    assert r.json()["next_kind"] == "validation" and r.json()["days"] == []

    for shown, kind in (("2026-12-23", "validation"), ("2026-12-24", "validation"),
                        ("2026-12-25", "test"), ("2026-12-26", "test")):  # fmt: skip
        queued = _post(client, "/advance", h)
        assert queued.status_code == 200
        assert queued.json()["business_date"] == shown and queued.json()["kind"] == kind
        assert client.get(API, headers=h).json()["job"] == "queued"
        _work()

    clock = client.get(API, headers=h).json()
    assert (
        clock["business_date"] == "2026-12-26" and clock["next_business_date"] is None
    )
    assert clock["job"] is None
    assert [d["business_date"] for d in clock["days"]] == [
        "2026-12-23", "2026-12-24", "2026-12-25", "2026-12-26",
    ]  # fmt: skip
    assert all(d["alerts"] > 0 for d in clock["days"])
    assert _post(client, "/advance", h).json()["detail"]["code"] == "REPLAY_DONE"


def test_a_second_click_while_a_day_is_queued_is_refused_and_a_retry_replays(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    h = superuser_token_headers
    _post(client, "/reset", h, json={"business_start": str(date(2026, 12, 23))})
    key = uuid.uuid4().hex
    first = _post(client, "/advance", h, key=key)
    again = _post(client, "/advance", h, key=key)  # the client retried a lost answer
    other = _post(client, "/advance", h)  # a second click

    assert again.json() == first.json()
    assert other.status_code == 409
    assert other.json()["detail"]["code"] == "ADVANCE_IN_PROGRESS"
    _work()
    assert client.get(API, headers=h).json()["business_date"] == "2026-12-23"


def test_applicants_cannot_drive_the_replay(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    assert client.get(API, headers=normal_user_token_headers).status_code == 403
    assert _post(client, "/advance", normal_user_token_headers).status_code == 403


def test_rolled_back_advance_leaves_no_job(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    h = superuser_token_headers
    reset = _post(client, "/reset", h, json={"business_start": "2026-12-23"})
    assert reset.status_code == 200
    run_id = reset.json()["run_id"]
    called: list[str] = []

    def fail_after_enqueue(_day: date, run: BusinessClock) -> date:
        called.append(run.run_id)
        raise RuntimeError("abort before commit")

    monkeypatch.setattr(replay_routes, "_shown", fail_after_enqueue)
    with pytest.raises(RuntimeError, match="abort before commit"):
        _post(client, "/advance", h)

    assert called == [run_id]
    assert _count_replay_jobs(run_id) == 0


def test_committed_advance_hides_job_until_commit_then_leaves_one_job(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    h = superuser_token_headers
    reset = _post(client, "/reset", h, json={"business_start": "2026-12-23"})
    assert reset.status_code == 200
    run_id = reset.json()["run_id"]
    real_shown = replay_routes._shown
    mid_tx_counts: list[int] = []

    def observe_before_commit(day: date, run: BusinessClock) -> date:
        mid_tx_counts.append(_count_replay_jobs(run.run_id))
        return real_shown(day, run)

    monkeypatch.setattr(replay_routes, "_shown", observe_before_commit)
    queued = _post(client, "/advance", h)
    assert queued.status_code == 200
    assert mid_tx_counts == [0]
    assert _count_replay_jobs(run_id) == 1

    second = _post(client, "/advance", h)
    assert second.status_code == 409
    assert second.json()["detail"]["code"] == "ADVANCE_IN_PROGRESS"
    assert _count_replay_jobs(run_id) == 1
    _work()


def test_an_alert_page_shows_only_its_own_investigation(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A played day's trace holds every alert's investigation; the alert's page asks for its
    own subtree of it, a few steps, not the whole day."""
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")  # no LLM trace of its own
    h = superuser_token_headers
    reset = _post(client, "/reset", h, json={"business_start": "2026-12-23"})
    assert reset.status_code == 200
    assert _post(client, "/advance", h).status_code == 200
    _work()

    with Session(engine) as s:
        run_id = s.exec(
            select(BusinessClock.run_id).where(col(BusinessClock.is_current))
        ).one()
        llm_run = select(Trace.subject_id).where(
            Trace.name == "investigator.run", col(Trace.subject_id).is_not(None)
        )
        case_id, alert_id = s.exec(
            select(ReviewCase.case_id, ReviewCase.alert_id).where(
                ReviewCase.kind == "transaction_alert",
                ReviewCase.run_id == run_id,
                col(ReviewCase.case_id).not_in(llm_run),  # no investigation of its own
            )
        ).first() or (None, None)
    assert case_id is not None

    traces = f"{settings.API_V1_STR}/traces"
    page = client.get(f"{settings.API_V1_STR}/cases/{case_id}", headers=h).json()
    assert page["trace_id"] is not None and page["trace_root"] is not None
    full = client.get(f"{traces}/{page['trace_id']}", headers=h).json()
    own = client.get(
        f"{traces}/{page['trace_id']}", params={"root": page["trace_root"]}, headers=h
    ).json()

    (root,) = [sp for sp in own["spans"] if sp["parent"] is None]
    assert root["name"] == "investigator.run" and root["attrs"]["alert_id"] == alert_id
    assert root["start_ms"] == 0  # times from the investigation's start
    assert 1 < len(own["spans"]) < len(full["spans"])
    assert own["trace"]["spans"] == len(own["spans"])
    assert own["trace"]["duration_ms"] == root["dur_ms"]
    missing = client.get(
        f"{traces}/{page['trace_id']}", params={"root": "nosuchspan"}, headers=h
    )
    assert missing.status_code == 404
