"""`build_tool_registry` on Postgres: a database error inside a tool is `TOOL_UNAVAILABLE`
and leaves no connection behind, a tool answers through the registry as it does directly,
and `POST /api/v1/chat` reaches a real 2A tool."""

import re
from collections.abc import Generator
from datetime import timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, text
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, col, select

from app.chatbot import registry
from app.chatbot.tools_analytics import get_aml_drift_and_network_overview
from app.core.config import settings
from app.core.db import engine
from app.core.security import create_access_token
from app.models import AlertRow, Role, User
from ekyc.agent.guardrails.numbers import number_matches
from tests.integration.utils.aml_network import NOW, seeded_network


def _timed_out(session: Session, **_kw: Any) -> dict[str, Any]:
    """A read Postgres cancels: a real `OperationalError` (QueryCanceled)."""
    conn = session.connection()
    conn.execute(text("SET LOCAL statement_timeout = 10"))
    conn.execute(text("SELECT pg_sleep(1)"))
    return {}


def _open() -> Session:
    return Session(engine)


def test_a_database_error_is_tool_unavailable_and_returns_the_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(OperationalError):  # the error is a real one
        with _open() as s:
            _timed_out(s)

    checked_out = engine.pool.checkedout()  # type: ignore[attr-defined]
    monkeypatch.setitem(registry.ANALYTICS_TOOLS, "get_aml_summary", _timed_out)
    out = registry.build_tool_registry(_open)["get_aml_summary"](
        start_date="2022-09-07", end_date="2022-09-07"
    )
    assert out["status"] == "error"
    assert out["data"] == {"error": "TOOL_UNAVAILABLE"}
    assert engine.pool.checkedout() == checked_out  # type: ignore[attr-defined]


@pytest.fixture
def seeded(db: Session) -> Generator[None]:
    with seeded_network(db):
        yield


@pytest.mark.usefixtures("seeded")
def test_a_bound_tool_answers_as_the_tool(db: Session) -> None:
    args = {"calendar_mode": "file", "top_clusters": 10}
    via = registry.build_tool_registry(_open)["get_aml_drift_and_network_overview"](
        **args
    )
    direct = get_aml_drift_and_network_overview(db, **args)
    via["meta"]["latency_ms"] = direct["meta"]["latency_ms"] = 0
    assert via["status"] == "ok"
    assert via == direct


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
