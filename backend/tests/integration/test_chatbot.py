from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.config import settings
from app.core.security import create_access_token
from app.models import AuditEventRow, ChatbotAuditLog, ChatConversation, Role, User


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


def test_chat_audit_and_feedback_share_the_idempotent_transaction(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")

    def headers() -> dict[str, str]:
        reviewer = User(
            email=f"audit-{uuid4().hex}@example.invalid",
            role=Role.reviewer,
            hashed_password="unused",
        )
        db.add(reviewer)
        db.commit()
        token = create_access_token(str(reviewer.id), timedelta(minutes=5))
        return {"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid4())}

    owner = headers()
    other = headers()
    path = "/api/v1/chat"
    query = {"session_id": str(uuid4()), "query": "Xem email specimen@example.invalid"}
    first = client.post(path, headers=owner, json=query)
    assert first.status_code == 200
    assert first.json()["status"] == "refused"
    assert client.post(path, headers=owner, json=query).json() == first.json()
    message_id = first.json()["message_id"]
    row = db.get(ChatbotAuditLog, message_id)
    assert row is not None
    assert row.pii_redacted and "example.invalid" not in row.query
    assert not row.guardrail_allowed
    assert row.guardrail_category == "BLOCKED_PII_OR_GROUND_TRUTH_LEAK"
    assert row.tools_called == []
    assert not row.output_guardrail_passed

    feedback = {
        "message_id": message_id,
        "rating": "up",
        "comment": "specimen@example.invalid",
    }
    assert (
        client.post("/api/v1/feedback", headers=other, json=feedback).status_code == 403
    )
    missing = {**feedback, "message_id": str(uuid4())}
    assert (
        client.post("/api/v1/feedback", headers=owner, json=missing).status_code == 404
    )
    submitted = {**owner, "Idempotency-Key": str(uuid4())}
    first_feedback = client.post("/api/v1/feedback", headers=submitted, json=feedback)
    assert first_feedback.status_code == 200
    assert (
        client.post("/api/feedback", headers=submitted, json=feedback).json()
        == first_feedback.json()
    )
    db.refresh(row)
    assert row.feedback_rating == "up"
    assert (
        row.feedback_comment is not None
        and "example.invalid" not in row.feedback_comment
    )
    assert row.reviewer_id is not None
    events = db.exec(
        select(AuditEventRow).where(
            AuditEventRow.actor == f"user:{row.reviewer_id}",
            AuditEventRow.type == "copilot.feedback",
        )
    ).all()
    assert len(events) == 1
