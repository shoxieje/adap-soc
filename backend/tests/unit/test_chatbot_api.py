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
