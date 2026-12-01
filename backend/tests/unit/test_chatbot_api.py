from collections.abc import Callable
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from pydantic import BaseModel
from sqlmodel import Session

from app.api.deps import get_current_user, get_db
from app.api.main import api_router
from app.api.routes import chat
from app.core.config import settings
from app.models import ChatConversation, Role, User


def test_chat_route_keeps_reviewer_sessions_separate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")
    app = FastAPI()
    app.include_router(chat.router, prefix="/api")
    app.include_router(api_router, prefix="/api/v1")
    reviewer = User(
        id=uuid4(),
        email="reviewer@example.invalid",
        role=Role.reviewer,
        hashed_password="unused",
    )
    app.dependency_overrides[get_current_user] = lambda: reviewer
    app.dependency_overrides[get_db] = lambda: None
    conversations: dict[tuple[object, str], ChatConversation] = {}

    def conversation(
        _session: Session, owner_id: UUID, session_id: str
    ) -> ChatConversation:
        return conversations.setdefault(
            (owner_id, session_id),
            ChatConversation(owner_id=owner_id, session_id=session_id),
        )

    def once(
        _session: Session,
        *,
        owner_id: UUID,
        scope: str,
        key: str,
        request: str,
        work: Callable[[], BaseModel],
    ) -> BaseModel:
        assert owner_id == reviewer.id
        assert scope == "copilot.chat"
        assert key == "intent"
        assert request
        return work()

    monkeypatch.setattr(chat, "locked_conversation", conversation)
    monkeypatch.setattr(chat, "once", once)
    monkeypatch.setattr(chat, "record_chat", lambda *_args: None)
    monkeypatch.setattr(chat, "snapshot_from_session", lambda _session: None)
    audit_rows: list[dict[str, object]] = []

    def save_turn(_session: Session, **fields: object) -> None:
        audit_rows.append(fields)

    monkeypatch.setattr(chat, "save_audit_log", save_turn)
    client = TestClient(app)

    def ask(
        query: str, session_id: str = "thread", path: str = "/api/chat"
    ) -> Response:
        return client.post(
            path,
            json={"session_id": session_id, "query": query},
            headers={"Idempotency-Key": "intent"},
        )

    assert ask("Giải thích luật AML RAPID_FAN_OUT").json()["status"] == "ok"
    follow_up = ask("Giải thích luật đó", path="/api/v1/chat")
    assert follow_up.status_code == 200
    assert follow_up.json()["tools_called"][0]["name"] == "get_aml_rule_detail"
    assert ask("Giải thích luật đó", "another-thread").json()["status"] == "refused"
    reviewer.id = uuid4()
    assert ask("Giải thích luật đó").json()["status"] == "refused"
    reviewer.role = Role.applicant
    assert ask("Tóm tắt AML").status_code == 403
    assert len(audit_rows) == 4
    assert audit_rows[0]["guardrail_allowed"] is True
    assert audit_rows[0]["output_guardrail_passed"] is True
    assert audit_rows[2]["guardrail_category"] == "BLOCKED_OFF_TOPIC"
    assert audit_rows[2]["tools_called"] == []


def test_feedback_is_idempotent_and_reviewer_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi import HTTPException

    app = FastAPI()
    app.include_router(api_router, prefix="/api/v1")
    reviewer = User(
        id=uuid4(),
        email="reviewer@example.invalid",
        role=Role.reviewer,
        hashed_password="unused",
    )
    app.dependency_overrides[get_current_user] = lambda: reviewer
    app.dependency_overrides[get_db] = lambda: None
    records: dict[str, tuple[str, BaseModel]] = {}
    events = []

    def once(
        _session: Session,
        *,
        owner_id: UUID,
        scope: str,
        key: str,
        request: str,
        work: Callable[[], BaseModel],
    ) -> BaseModel:
        assert (owner_id, scope) == (reviewer.id, "copilot.feedback")
        if key not in records:
            records[key] = (request, work())
        stored_hash, response = records[key]
        if stored_hash != request:
            raise HTTPException(status_code=422)
        return response

    class Audit:
        def __init__(self, _session: Session) -> None:
            pass

        def append(self, **event: object) -> None:
            events.append(event)

    monkeypatch.setattr(chat, "once", once)
    monkeypatch.setattr(chat, "SqlAuditLog", Audit)
    message_id = str(uuid4())
    comments: list[str | None] = []

    def save(
        _session: Session, mid: str, owner_id: UUID, _rating: str, comment: str | None
    ) -> str:
        if mid != message_id:
            return "not_found"
        if owner_id != reviewer_id:
            return "forbidden"
        comments.append(comment)
        return "saved"

    reviewer_id = reviewer.id
    monkeypatch.setattr(chat, "save_feedback", save)
    body = {
        "message_id": message_id,
        "rating": "up",
        "comment": "person@example.invalid",
    }
    with TestClient(app) as client:
        headers = {"Idempotency-Key": "feedback-1"}
        assert client.post("/api/v1/feedback", json=body).status_code == 422
        assert client.post("/api/v1/feedback", json=body, headers=headers).json() == {
            "saved": True,
            "message_id": message_id,
        }
        assert (
            client.post("/api/v1/feedback", json=body, headers=headers).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/feedback", json={**body, "rating": "down"}, headers=headers
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/feedback",
                json={**body, "message_id": str(uuid4())},
                headers={"Idempotency-Key": "unknown"},
            ).status_code
            == 404
        )
        reviewer.id = uuid4()
        assert (
            client.post(
                "/api/v1/feedback", json=body, headers={"Idempotency-Key": "foreign"}
            ).status_code
            == 403
        )
        reviewer.id = reviewer_id
        reviewer.role = Role.applicant
        assert (
            client.post("/api/v1/feedback", json=body, headers=headers).status_code
            == 403
        )
    assert comments == ["person@example.invalid"]
    assert events == [
        {
            "actor": f"user:{reviewer.id}",
            "event_type": "copilot.feedback",
            "payload": {"message_id": message_id, "rating": "up", "comment": "[đã ẩn]"},
        }
    ]


def test_catalog_supplies_explicit_filters_and_real_glossary() -> None:
    from datetime import date

    from ekyc.agent.copilot.router import plan_tools
    from ekyc.contracts.chatbot import TOP_K_BREAKDOWN_MAX, TOP_K_RULES_MAX

    catalog = chat.routing_catalog()
    assert len(catalog.rule_ids) == 33
    assert len(catalog.term_names) == 32
    today = date(2022, 9, 8)

    def plan(query: str, category: str) -> dict[str, dict[str, object]]:
        return dict(
            plan_tools(query, "ALLOWED_" + category, "file", [], today, catalog).calls
        )

    summary = plan(
        "tong hop canh bao aml dang tham dinh wire bang euro", "DAILY_SUMMARY"
    )["get_aml_summary"]
    assert (
        summary["review_status"],
        summary["payment_format"],
        summary["currency"],
    ) == ("in_review", "Wire", "Euro")
    assert (
        "review_status"
        not in plan("tong hop canh bao aml", "DAILY_SUMMARY")["get_aml_summary"]
    )
    assert (
        "currency"
        not in plan("tong hop canh bao aml", "DAILY_SUMMARY")["get_aml_summary"]
    )
    assert (
        "currency"
        not in plan("tong hop canh bao aml kenh bitcoin", "DAILY_SUMMARY")[
            "get_aml_summary"
        ]
    )
    assert (
        plan("tong hop canh bao aml bang bitcoin", "DAILY_SUMMARY")["get_aml_summary"][
            "currency"
        ]
        == "Bitcoin"
    )
    assert (
        "top_k"
        not in plan("top 3.5 quy chuan", "RULE_EXPLANATION")["get_top_flagged_rules"]
    )
    for text, dimension in (
        ("kenh", "payment_format"),
        ("tien te", "currency"),
        ("kenh va tien te", "both"),
    ):
        breakdown = plan(f"top 90 theo {text}", "CHANNEL_CURRENCY")[
            "get_channel_and_currency_breakdown"
        ]
        assert (breakdown["breakdown_by"], breakdown["top_k"]) == (
            dimension,
            TOP_K_BREAKDOWN_MAX,
        )
    assert (
        plan("top 99 quy chuan", "RULE_EXPLANATION")["get_top_flagged_rules"]["top_k"]
        == TOP_K_RULES_MAX
    )
    assert (
        plan("dieu 28 noi gi", "BANKING_AML_KNOWLEDGE")["lookup_banking_term"]["term"]
        == "dieu 28"
    )
    assert (
        plan("27/2025/tt-nhnn noi gi", "BANKING_AML_KNOWLEDGE")["lookup_banking_term"][
            "term"
        ]
        == "27/2025/tt-nhnn"
    )


def test_latest_replay_days_follow_the_current_clock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import date

    from app.chatbot._common import ClockSnapshot
    from ekyc.agent.copilot.router import ConversationMemory, prepare_query

    file_day = date(2022, 9, 9)
    clock = ClockSnapshot(
        run_id=str(uuid4()), offset_days=10, last_day=file_day, replay_days=(file_day,)
    )
    monkeypatch.setattr(chat, "snapshot_from_session", lambda _session: clock)
    with Session() as session:
        last_days, first_file_day = chat._replay_dates(session)
    assert last_days == {"file": file_day, "business": date(2022, 9, 19)}
    assert first_file_day == file_day
    _, calendar, _ = prepare_query(
        "Tóm tắt AML ngày 2022-09-09",
        last_days,
        ConversationMemory(),
        chat.routing_catalog(),
        first_file_day,
    )
    assert calendar == "file"
    _, calendar, _ = prepare_query(
        "Tóm tắt AML theo lịch nghiệp vụ 2022-09-09",
        last_days,
        ConversationMemory(),
        chat.routing_catalog(),
        first_file_day,
    )
    assert calendar == "business"


def test_feedback_returns_conflict_on_database_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from psycopg.errors import LockNotAvailable
    from sqlalchemy.exc import OperationalError

    app = FastAPI()
    app.include_router(api_router, prefix="/api/v1")
    reviewer = User(
        email="lock@example.invalid", role=Role.reviewer, hashed_password="unused"
    )
    app.dependency_overrides[get_current_user] = lambda: reviewer
    with Session() as session:
        app.dependency_overrides[get_db] = lambda: session

        def locked(*_args: object, **_kwargs: object) -> None:
            raise OperationalError(None, None, LockNotAvailable())

        monkeypatch.setattr(chat, "once", locked)
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post(
                "/api/v1/feedback",
                json={"message_id": str(uuid4()), "rating": "up"},
                headers={"Idempotency-Key": "locked"},
            )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "IDEMPOTENCY_IN_PROGRESS"
