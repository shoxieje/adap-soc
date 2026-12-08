"""Unit tests for the chat route's catalog, replay dates, context, and turn wiring."""

from datetime import date
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.api.deps import get_current_user, get_db
from app.api.routes import chat
from app.chatbot._common import ClockSnapshot
from app.models import Role, User
from ekyc.agent.llm import DisabledLLM
from tests.chatbot_fakes import FAKE_TOOL_REGISTRY


def test_assistant_catalog_loads_rules_glossary_and_legal_docs() -> None:
    catalog = chat.assistant_catalog()
    assert len(catalog.rule_ids) == 33
    assert "PASS_THROUGH" in catalog.rule_ids
    assert len(catalog.glossary_aliases) >= 32
    assert {doc.doc_id for doc in catalog.legal_documents} >= {
        "LPCRT_2022",
        "QD11_2023",
        "TT27_2025",
    }


def test_law_reader_is_staff_only_and_returns_the_full_tree() -> None:
    app = FastAPI()
    app.include_router(chat.router)
    client = TestClient(app)
    assert client.get("/laws/QD11_2023").status_code == 401
    applicant = User(
        id=uuid4(),
        email="applicant@example.invalid",
        role=Role.applicant,
        hashed_password="unused",
    )
    app.dependency_overrides[get_current_user] = lambda: applicant
    assert client.get("/laws/QD11_2023").status_code == 403
    reviewer = User(
        id=uuid4(),
        email="reviewer@example.invalid",
        role=Role.reviewer,
        hashed_password="unused",
    )
    app.dependency_overrides[get_current_user] = lambda: reviewer
    response = client.get("/laws/QD11_2023")
    assert response.status_code == 200
    assert response.json()["document"]["article_refs"] == [
        f"QD11_2023/D{n}" for n in range(1, 5)
    ]
    assert response.json()["nodes"][-1]["source_url"].endswith("#page=2")
    assert client.get("/laws/MISSING").status_code == 404


def test_replay_dates_follow_the_current_clock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    file_day = date(2022, 9, 9)
    clock = ClockSnapshot(
        run_id=str(uuid4()), offset_days=10, last_day=file_day, replay_days=(file_day,)
    )
    monkeypatch.setattr(chat, "snapshot_from_session", lambda _session: clock)
    with Session() as session:
        last_days, first_file_day = chat._replay_dates(session)
    assert last_days == {"file": file_day, "business": date(2022, 9, 19)}
    assert first_file_day == file_day


def test_assistant_context_reads_replay_window_and_catalog_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(chat, "snapshot_from_session", lambda _session: None)
    with Session() as session:
        empty_ctx = chat.assistant_context(session, None)  # type: ignore[arg-type]
    assert empty_ctx.has_data is False
    assert empty_ctx.run_id is None
    assert empty_ctx.rule_count == 33
    assert empty_ctx.legal_doc_count >= 3

    d1, d2, d3 = date(2022, 9, 7), date(2022, 9, 8), date(2022, 9, 9)
    clock = ClockSnapshot(
        run_id="run-123",
        offset_days=10,
        last_day=d2,
        replay_days=(d1, d2, d3),
    )
    monkeypatch.setattr(chat, "snapshot_from_session", lambda _session: clock)
    with Session() as session:
        ctx = chat.assistant_context(session, None)  # type: ignore[arg-type]
    assert ctx.has_data is True
    assert ctx.run_id == "run-123"
    assert (ctx.business_start, ctx.business_end) == ("2022-09-17", "2022-09-18")


def test_chat_route_persists_turn_and_records_trace_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextlib import contextmanager

    reviewer = User(
        id=uuid4(),
        email="reviewer@example.invalid",
        role=Role.reviewer,
        hashed_password="unused",
    )
    saved_turns: list[dict[str, Any]] = []
    saved_contexts: list[dict[str, Any]] = []
    saved_titles: list[str | None] = []
    trace_notes: list[dict[str, Any]] = []

    class FakeTrace:
        def note(self, **fields: Any) -> None:
            trace_notes.append(fields)

    @contextmanager
    def fake_trace(*_args: Any, **_kwargs: Any) -> Any:
        yield FakeTrace()

    @contextmanager
    def fake_llm() -> Any:
        yield DisabledLLM()

    class FakeSession:
        def rollback(self) -> None:
            pass

    def fake_db() -> Any:
        yield FakeSession()

    monkeypatch.setattr(chat, "replayed", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        chat, "read_conversation", lambda *_a, **_kw: ({}, len(saved_turns), False)
    )
    monkeypatch.setattr(
        chat,
        "_replay_dates",
        lambda _s: (
            {"file": date(2022, 9, 10), "business": date(2026, 11, 29)},
            date(2022, 9, 7),
        ),
    )
    monkeypatch.setattr(chat, "build_tool_registry", lambda _open: FAKE_TOOL_REGISTRY)
    monkeypatch.setattr(chat, "configured_llm", fake_llm)
    monkeypatch.setattr(chat, "record_trace", fake_trace)

    def fake_advance(
        _s: Any,
        _o: Any,
        _sid: str,
        *,
        read_turns: int,
        context: dict[str, Any],
        title: str | None,
    ) -> bool:
        del read_turns
        saved_contexts.append(context)
        saved_titles.append(title)
        return True

    monkeypatch.setattr(chat, "advance_conversation", fake_advance)
    monkeypatch.setattr(chat, "save_turn", lambda _s, **kw: saved_turns.append(kw))
    monkeypatch.setattr(chat, "record_chat", lambda *_a, **_kw: None)
    monkeypatch.setattr(chat, "once", lambda _s, **kw: kw["work"]())

    app = FastAPI()
    app.include_router(chat.router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: reviewer
    app.dependency_overrides[get_db] = fake_db

    with TestClient(app) as client:
        ok_resp = client.post(
            "/api/v1/chat",
            json={
                "session_id": "s-route",
                "query": "Giải thích quy chuẩn PASS_THROUGH",
            },
            headers={"Idempotency-Key": uuid4().hex},
        )
        assert ok_resp.status_code == 200
        body = ok_resp.json()
        assert body["status"] == "ok"
        assert saved_turns[0]["guardrail_allowed"] is True
        assert saved_turns[0]["guardrail_category"] == "allowed"
        assert saved_turns[0]["stop_reason"] == "fallback"
        assert len(saved_contexts[0]["turns"]) == 1
        assert saved_titles[0] == "Giải thích quy chuẩn PASS_THROUGH"
        assert saved_turns[0]["question"] == "Giải thích quy chuẩn PASS_THROUGH"
        assert saved_turns[0]["citations"][0]["source_id"] == "PASS_THROUGH"
        assert trace_notes[0] == {"outcome": "ok", "stop_reason": "fallback"}

        blocked_resp = client.post(
            "/api/v1/chat",
            json={"session_id": "s-route", "query": "Vui lòng mở khóa tài khoản này."},
            headers={"Idempotency-Key": uuid4().hex},
        )
        assert blocked_resp.status_code == 200
        assert blocked_resp.json()["status"] == "refused"
        assert saved_turns[1]["guardrail_allowed"] is False
        assert saved_turns[1]["guardrail_category"] == "action_request"
        assert saved_turns[1]["stop_reason"] == "blocked"
        assert saved_contexts[1] == {"turns": []}
        assert saved_titles[1] is None  # a blocked question never titles a conversation
        assert trace_notes[1] == {"outcome": "refused", "stop_reason": "blocked"}
