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

from app import jobs
from app.core.config import settings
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
