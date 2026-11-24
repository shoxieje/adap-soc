"""Live review endpoints and Postgres LISTEN/NOTIFY SSE stream on real Postgres."""

import asyncio
import json
import uuid
from collections.abc import MutableMapping
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.config import settings
from app.core.db import engine
from app.live_review import live_hub, mint_live_token, notify_case
from app.main import app
from app.models import Capture, CaptureKind, CheckRun, OnboardingSession, User
from ekyc.policy.thresholds import load_thresholds
from tests.integration.utils.user import create_random_user

API = f"{settings.API_V1_STR}/review/live"


async def _open_sse(
    token: str,
) -> tuple[dict[str, Any], asyncio.Queue[str], str, asyncio.Event, asyncio.Task[None]]:
    chunks: asyncio.Queue[str] = asyncio.Queue()
    disconnect = asyncio.Event()
    meta: dict[str, Any] = {}

    async def recv() -> dict[str, Any]:
        await disconnect.wait()
        return {"type": "http.disconnect"}

    async def send(msg: MutableMapping[str, Any]) -> None:
        if msg["type"] == "http.response.start":
            meta["status"] = msg["status"]
            meta["headers"] = {
                k.decode().lower(): v.decode() for k, v in msg["headers"]
            }
        elif msg["type"] == "http.response.body" and msg.get("body"):
            chunks.put_nowait(msg["body"].decode())

    path = f"{API}/stream"
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": f"token={token}".encode(),
        "headers": [],
    }
    task = asyncio.create_task(app(scope, recv, send))
    return meta, chunks, await asyncio.wait_for(chunks.get(), 3.0), disconnect, task


def _run_row(
    case_id: str,
    owner_id: uuid.UUID,
    check: str,
    status: str,
    score: float,
    thr: float,
    timings: dict[str, int],
) -> CheckRun:
    return CheckRun(
        case_id=case_id,
        owner_id=owner_id,
        source="app",
        trace_id=uuid.uuid4().hex[:16],
        check_name=check,
        input_refs={},
        input_hash="0" * 64,
        status=status,
        score=score,
        direction="higher_is_safer",
        threshold=thr,
        reasons=[],
        evidence={},
        model_version="test-1",
        latency_ms=sum(timings.values()),
        timings_ms=timings,
        cold_start=False,
        content_hash="1" * 64,
    )


def test_stream_delivers_committed_notify_to_two_clients_and_skips_rollback(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    tok_res = client.post(f"{API}/token", headers=superuser_token_headers)
    assert tok_res.status_code == 200
    token = tok_res.json()["token"]
    rolled_back, committed = (
        f"case-rb-{uuid.uuid4().hex[:8]}",
        f"case-ok-{uuid.uuid4().hex[:8]}",
    )

    async def exercise() -> None:
        s1, s2 = await _open_sse(token), await _open_sse(token)
        try:
            for meta, _, first, _, _ in (s1, s2):
                assert meta["status"] == 200
                assert meta["headers"]["content-type"].startswith("text/event-stream")
                assert meta["headers"]["cache-control"] == "no-cache"
                assert meta["headers"]["x-accel-buffering"] == "no"
                assert first == "retry: 3000\n\n"
            with Session(engine) as s:
                notify_case(s, rolled_back)
                s.rollback()
            with Session(engine) as s:
                notify_case(s, committed)
                s.commit()
            expected = f"event: changed\ndata: {json.dumps({'case_id': committed})}\n\n"
            for _, chunks, _, _, _ in (s1, s2):
                assert await asyncio.wait_for(chunks.get(), 3.0) == expected
                with pytest.raises(TimeoutError):
                    await asyncio.wait_for(chunks.get(), 0.2)
        finally:
            for _, _, _, disc, task in (s1, s2):
                disc.set()
                await asyncio.wait_for(task, 3.0)
        assert live_hub.subscriber_count == 0

    asyncio.run(exercise())


def test_stream_rejects_bad_or_missing_token_with_401(client: TestClient) -> None:
    assert client.get(f"{API}/stream", params={"token": "bad.token"}).status_code == 401
    assert client.get(f"{API}/stream").status_code == 401


def test_live_read_reports_front_only_step_and_check_states(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    applicant = create_random_user(db)
    applicant.full_name = "Nguyễn Văn Mẫu"
    cap_id, case_id = uuid.uuid4().hex, f"case-live-{uuid.uuid4().hex[:8]}"
    db.add(applicant)
    db.add(Capture(id=cap_id, owner_id=applicant.id, kind=CaptureKind.card_front))
    db.add(
        OnboardingSession(
            case_id=case_id, owner_id=applicant.id, front_capture_id=cap_id
        )
    )
    db.commit()

    item = next(
        x
        for x in client.get(API, headers=superuser_token_headers).json()
        if x["case_id"] == case_id
    )
    expected_checks = load_thresholds().required_checks
    assert (
        item["applicant"] == "Nguyễn Văn Mẫu"
        and item["step"] == "card_back"
        and item["outcome"] is None
    )
    assert cap_id not in json.dumps(item)
    assert [c["check"] for c in item["checks"]] == expected_checks
    assert all(c["state"] == "waiting" for c in item["checks"])

    db.add(
        _run_row(
            case_id,
            applicant.id,
            "quality_gate",
            "pass",
            0.91,
            0.5,
            {"detect": 12, "score": 8},
        )
    )
    db.add(_run_row(case_id, applicant.id, "ocr", "grey", 0.65, 0.75, {"infer": 45}))
    db.commit()

    after = next(
        x
        for x in client.get(API, headers=superuser_token_headers).json()
        if x["case_id"] == case_id
    )
    by_name = {c["check"]: c for c in after["checks"]}
    assert by_name["quality_gate"] == {
        "check": "quality_gate",
        "state": "done",
        "status": "pass",
        "score": 0.91,
        "threshold": 0.5,
        "direction": "higher_is_safer",
        "duration_ms": 20,
    }
    assert by_name["ocr"]["state"] == "done" and by_name["ocr"]["duration_ms"] == 45
    assert (
        sum(c["state"] == "waiting" for c in after["checks"])
        == len(expected_checks) - 2
    )


def test_applicant_gets_403_on_all_three_live_review_routes(
    client: TestClient, normal_user_token_headers: dict[str, str], db: Session
) -> None:
    user = db.exec(select(User).where(User.email == settings.EMAIL_TEST_USER)).one()
    app_tok = mint_live_token(str(user.id), secret=settings.SECRET_KEY)
    assert client.get(API, headers=normal_user_token_headers).status_code == 403
    assert (
        client.post(f"{API}/token", headers=normal_user_token_headers).status_code
        == 403
    )
    # The stream reads only its own token, never the login header.
    assert (
        client.get(f"{API}/stream", headers=normal_user_token_headers).status_code
        == 401
    )
    assert client.get(f"{API}/stream", params={"token": app_tok}).status_code == 403
