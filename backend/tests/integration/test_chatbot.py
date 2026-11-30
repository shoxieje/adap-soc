from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.config import settings
from app.core.security import create_access_token
from app.models import AuditEventRow, ChatConversation, Role, User


def test_chat_persists_context_and_replays_the_same_turn(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")
    reviewer = User(
        email=f"copilot-{uuid4().hex}@example.invalid",
        role=Role.reviewer,
        hashed_password="unused",
    )
    db.add(reviewer)
    db.commit()
    owner_id = reviewer.id
    thread = str(uuid4())
    key = str(uuid4())
    token = create_access_token(str(owner_id), timedelta(minutes=5))
    headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": key}
    query = {"session_id": thread, "query": "Giải thích luật AML RAPID_FAN_OUT"}

    first = client.post("/api/chat", headers=headers, json=query)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "ok"
    assert (
        client.post("/api/v1/chat", headers=headers, json=query).json() == first.json()
    )
    audit = select(AuditEventRow).where(
        AuditEventRow.actor == f"user:{owner_id}", AuditEventRow.type == "copilot.chat"
    )
    assert len(db.exec(audit).all()) == 1
    stored = db.get(ChatConversation, (owner_id, thread))
    assert stored is not None and stored.context["rule_id"] == "RAPID_FAN_OUT"

    follow_up = {"session_id": thread, "query": "Giải thích luật đó"}
    reused = client.post("/api/chat", headers=headers, json=follow_up)
    assert reused.status_code == 422
    assert reused.json()["detail"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    headers["Idempotency-Key"] = str(uuid4())
    answer = client.post("/api/chat", headers=headers, json=follow_up)
    assert answer.status_code == 200, answer.text
    assert answer.json()["citations"][0]["source_id"] == "RAPID_FAN_OUT"
