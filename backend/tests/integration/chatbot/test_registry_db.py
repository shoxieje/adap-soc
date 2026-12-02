"""`build_tool_registry` on Postgres: a database error inside a tool leaves the request's
transaction usable, a bound tool answers as the tool does, and `POST /api/v1/chat` reaches a
real 2A tool."""

import re
from collections.abc import Generator
from datetime import timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, text
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlmodel import Session, col, select

from app.chatbot import registry
from app.chatbot.tools_analytics import get_aml_drift_and_network_overview
from app.core.config import settings
from app.core.security import create_access_token
from app.models import AlertRow, BusinessClock, Role, User
from ekyc.agent.guardrails.numbers import number_matches
from tests.integration.utils.aml_network import D7, NOW, seeded_network

PROBE = "registry-it-probe"


def _timed_out(session: Session, **_kw: Any) -> dict[str, Any]:
    """A read Postgres cancels: a real `OperationalError` (QueryCanceled)."""
    conn = session.connection()
    conn.execute(text("SET LOCAL statement_timeout = 10"))
    conn.execute(text("SELECT pg_sleep(1)"))
    return {}


@pytest.fixture
def clean(db: Session) -> Generator[None]:
    yield
    db.rollback()
    db.connection().execute(
        delete(BusinessClock).where(col(BusinessClock.run_id) == PROBE)
    )
    db.commit()


@pytest.mark.usefixtures("clean")
def test_a_database_error_leaves_the_transaction_usable(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(OperationalError):  # the error is a real one
        _timed_out(db)
    db.rollback()

    monkeypatch.setitem(registry.ANALYTICS_TOOLS, "get_aml_summary", _timed_out)
    out = registry.build_tool_registry(db)["get_aml_summary"](
        start_date="2022-09-07", end_date="2022-09-07"
    )

    assert out["status"] == "error"
    assert out["data"] == {"error": "TOOL_UNAVAILABLE"}
    # the same transaction still reads and writes, and the timeout went with the savepoint
    assert db.exec(select(func.count()).select_from(BusinessClock)).one() >= 0
    db.connection().execute(text("SELECT pg_sleep(0.05)"))
    db.add(BusinessClock(run_id=PROBE, offset_days=0, is_current=False))
    db.flush()
    db.commit()
    assert db.get(BusinessClock, PROBE) is not None


def test_without_the_savepoint_the_transaction_would_be_aborted(db: Session) -> None:
    """Why the registry needs its savepoint."""
    with pytest.raises(OperationalError):
        _timed_out(db)
    with pytest.raises(DBAPIError, match="current transaction is aborted"):
        db.connection().execute(text("SELECT 1"))
    db.rollback()


@pytest.fixture
def seeded(db: Session) -> Generator[None]:
    with seeded_network(db):
        yield


@pytest.mark.usefixtures("seeded")
def test_a_bound_tool_answers_as_the_tool(db: Session) -> None:
    args = {"calendar_mode": "file", "top_clusters": 10}
    via = registry.build_tool_registry(db)["get_aml_drift_and_network_overview"](**args)
    direct = get_aml_drift_and_network_overview(db, **args)
    via["meta"]["latency_ms"] = direct["meta"]["latency_ms"] = 0
    assert via["status"] == "ok"
    assert via == direct


@pytest.mark.usefixtures("seeded")
def test_the_available_days_are_the_seeded_runs(db: Session) -> None:
    assert registry.available_days(db) == {"business": D7, "file": D7}


@pytest.mark.usefixtures("seeded")
def test_a_chat_request_answers_from_the_real_summary_tool(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")
    reviewer = User(
        email=f"registry-{uuid4().hex}@example.invalid",
        role=Role.reviewer,
        hashed_password="unused",
    )
    db.add(reviewer)
    db.commit()
    token = create_access_token(str(reviewer.id), timedelta(minutes=5))
    headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid4())}
    alerts = db.exec(
        select(func.count()).select_from(AlertRow).where(col(AlertRow.run_id) == NOW)
    ).one()

    r = client.post(
        f"{settings.API_V1_STR}/chat",
        headers=headers,
        json={
            "session_id": str(uuid4()),
            "query": "Tóm tắt cảnh báo AML ngày 2022-09-07",
        },
    )

    assert r.status_code == 200, r.text
    reply = r.json()
    assert reply["status"] == "ok"  # answered
    assert ("get_aml_summary", "ok") in [
        (t["name"], t["status"]) for t in reply["tools_called"]
    ]
    # the real count is in the answer, compared as the output guardrail compares a number
    # (whatever the wording): not a fixed string
    quoted = re.findall(r"[+-]?[0-9]+(?:[.,][0-9]+)*", reply["answer_markdown"])
    assert any(number_matches(q, alerts, ratio=False) for q in quoted), reply
    assert alerts == 16  # every alert of the seeded run on 7 Sep, open or not
