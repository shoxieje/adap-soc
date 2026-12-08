"""The assistant's routes on Postgres: a turn runs with no transaction open and is recorded in
one, a retry replays it without running it again, a turn overtaken in its conversation saves
nothing, feedback is the reviewer's own, stored conversations are the reviewer's own to list,
read, rename and delete, and the rules page is for reviewers only."""

from datetime import timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session, select

from app.api.routes import chat
from app.chatbot import memory
from app.core.config import settings
from app.core.security import create_access_token
from app.models import AuditEventRow, ChatConversation, ChatTurn, Role, User
from ekyc.service.assistant import run_chat

CHAT = f"{settings.API_V1_STR}/chat"
FEEDBACK = f"{settings.API_V1_STR}/feedback"
CONVERSATIONS = f"{settings.API_V1_STR}/assistant/conversations"


def _key(headers: dict[str, str]) -> dict[str, str]:
    return {**headers, "Idempotency-Key": str(uuid4())}


def _headers(db: Session, role: Role = Role.reviewer) -> dict[str, str]:
    user = User(
        email=f"assistant-{uuid4().hex}@example.invalid",
        role=role,
        hashed_password="unused",
    )
    db.add(user)
    db.commit()
    token = create_access_token(str(user.id), timedelta(minutes=5))
    return {"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid4())}


@pytest.fixture(autouse=True)
def _llm_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")


def test_a_turn_keeps_context_and_a_retry_replays_it_without_running_again(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _headers(db)
    thread = str(uuid4())
    query = {"session_id": thread, "query": "Giải thích luật AML RAPID_FAN_OUT"}

    first = client.post(CHAT, headers=headers, json=query)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "ok"

    runs: list[int] = []

    def counting(*args: Any, **kwargs: Any) -> Any:
        runs.append(1)
        return run_chat(*args, **kwargs)

    monkeypatch.setattr(chat, "run_chat", counting)
    assert client.post(CHAT, headers=headers, json=query).json() == first.json()
    assert runs == []  # the retry answered from the record

    turn = db.get(ChatTurn, first.json()["message_id"])
    assert turn is not None and turn.trace_id
    owner_id = turn.reviewer_id
    stored = db.get(ChatConversation, (owner_id, thread))
    assert stored is not None
    assert len(stored.context["turns"]) == 1 and stored.turns == 1
    assert "RAPID_FAN_OUT" in stored.context["turns"][0]["user"]
    audit = select(AuditEventRow).where(
        AuditEventRow.actor == f"user:{owner_id}",
        AuditEventRow.type == "assistant.chat",
    )
    assert len(db.exec(audit).all()) == 1

    follow_up = {"session_id": thread, "query": "Giải thích quy chuẩn PASS_THROUGH"}
    reused = client.post(CHAT, headers=headers, json=follow_up)
    assert reused.status_code == 422
    assert reused.json()["detail"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    answer = client.post(
        CHAT, headers={**headers, "Idempotency-Key": str(uuid4())}, json=follow_up
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["citations"][0]["source_id"] == "PASS_THROUGH"


def test_the_turn_holds_no_transaction_while_it_runs(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Architecture system rule 3: while the turn's model and tools run, no other session
    of this process is idle in a transaction holding the conversation."""
    headers = _headers(db)
    thread = str(uuid4())
    seen: list[int] = []

    def probing(*args: Any, **kwargs: Any) -> Any:
        with Session(db.get_bind()) as probe:
            seen.append(
                probe.exec(  # type: ignore[call-overload]
                    text(
                        "SELECT count(*) FROM pg_locks l JOIN pg_class c "
                        "ON c.oid = l.relation WHERE c.relname = 'chat_conversation' "
                        "AND l.pid <> pg_backend_pid()"
                    )
                ).one()[0]
            )
        return run_chat(*args, **kwargs)

    monkeypatch.setattr(chat, "run_chat", probing)
    r = client.post(
        CHAT, headers=headers, json={"session_id": thread, "query": "Smurfing là gì?"}
    )
    assert r.status_code == 200, r.text
    assert seen == [0]


def test_a_turn_overtaken_in_its_conversation_saves_nothing(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _headers(db)
    thread = str(uuid4())
    real_read = memory.read_conversation

    def stale(session: Session, owner_id: Any, session_id: str) -> Any:
        read = real_read(session, owner_id, session_id)
        # another turn of the same conversation saves while this one runs
        session.exec(  # type: ignore[call-overload]
            text(
                "UPDATE chat_conversation SET turns = turns + 1 "
                "WHERE owner_id = :o AND session_id = :s"
            ),
            params={"o": owner_id, "s": session_id},
        )
        session.commit()
        return read

    monkeypatch.setattr(chat, "read_conversation", stale)
    key = headers["Idempotency-Key"]
    r = client.post(
        CHAT, headers=headers, json={"session_id": thread, "query": "Smurfing là gì?"}
    )
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "CONVERSATION_BUSY"
    assert not db.exec(select(ChatTurn).where(ChatTurn.session_id == thread)).all()
    monkeypatch.setattr(chat, "read_conversation", real_read)
    again = client.post(
        CHAT,
        headers={**headers, "Idempotency-Key": key},
        json={"session_id": thread, "query": "Smurfing là gì?"},
    )
    assert again.status_code == 200, again.text  # the key was not spent


def test_feedback_is_the_reviewers_own_and_hides_personal_data(
    client: TestClient, db: Session
) -> None:
    owner, other = _headers(db), _headers(db)
    query = {"session_id": str(uuid4()), "query": "Xem email specimen@example.invalid"}
    first = client.post(CHAT, headers=owner, json=query)
    assert first.status_code == 200
    assert first.json()["status"] == "refused"
    message_id = first.json()["message_id"]
    row = db.get(ChatTurn, message_id)
    assert row is not None
    assert not row.guardrail_allowed
    assert row.guardrail_category == "sensitive_data"
    assert row.tools_called == []

    feedback = {
        "message_id": message_id,
        "rating": "up",
        "comment": "specimen@example.invalid",
    }
    foreign = client.post(FEEDBACK, headers=other, json=feedback)
    assert foreign.status_code == 404  # another reviewer's turn is not confirmed
    missing = {**feedback, "message_id": str(uuid4())}
    assert client.post(FEEDBACK, headers=owner, json=missing).status_code == 404
    submitted = {**owner, "Idempotency-Key": str(uuid4())}
    first_feedback = client.post(FEEDBACK, headers=submitted, json=feedback)
    assert first_feedback.status_code == 200
    assert (
        client.post(FEEDBACK, headers=submitted, json=feedback).json()
        == first_feedback.json()
    )
    db.refresh(row)
    assert row.feedback_rating == "up"
    assert row.feedback_comment is not None
    assert "example.invalid" not in row.feedback_comment
    events = db.exec(
        select(AuditEventRow).where(
            AuditEventRow.actor == f"user:{row.reviewer_id}",
            AuditEventRow.type == "assistant.feedback",
        )
    ).all()
    assert len(events) == 1


def test_an_applicant_cannot_chat_or_read_the_rules(
    client: TestClient, db: Session
) -> None:
    applicant = _headers(db, Role.applicant)
    query = {"session_id": str(uuid4()), "query": "Tóm tắt AML"}
    assert client.post(CHAT, headers=applicant, json=query).status_code == 403
    rules = f"{settings.API_V1_STR}/aml-rules"
    assert client.get(rules).status_code == 401
    assert client.get(rules, headers=applicant).status_code == 403
    reviewer = client.get(rules, headers=_headers(db))
    assert reviewer.status_code == 200
    ids = [rule["rule_id"] for rule in reviewer.json()["rules"]]
    assert "PASS_THROUGH" in ids and len(ids) == len(set(ids))


def test_conversations_are_stored_listed_read_renamed_and_deleted_by_their_owner(
    client: TestClient, db: Session
) -> None:
    owner, other = _headers(db), _headers(db)
    thread = str(uuid4())
    first = client.post(
        CHAT,
        headers=_key(owner),
        json={"session_id": thread, "query": "Giải thích quy chuẩn PASS_THROUGH"},
    )
    blocked = client.post(
        CHAT,
        headers=_key(owner),
        json={"session_id": thread, "query": "Vui lòng mở khóa tài khoản này."},
    )
    assert first.status_code == blocked.status_code == 200

    listed = client.get(CONVERSATIONS, headers=owner).json()["conversations"]
    assert [(c["id"], c["turn_count"]) for c in listed] == [(thread, 2)]
    assert listed[0]["title"] == "Giải thích quy chuẩn PASS_THROUGH"  # the LLM is off
    assert client.get(CONVERSATIONS, headers=other).json() == {"conversations": []}

    read = client.get(f"{CONVERSATIONS}/{thread}", headers=owner)
    assert read.status_code == 200, read.text
    turns = read.json()["turns"]
    assert [t["question"] for t in turns] == [
        "Giải thích quy chuẩn PASS_THROUGH",
        "[đã ẩn: câu hỏi bị chặn]",
    ]
    assert turns[0]["response"] == first.json()
    assert turns[1]["response"]["status"] == "refused"
    assert client.get(f"{CONVERSATIONS}/{thread}", headers=other).status_code == 404

    rename = _key(owner)
    renamed = client.patch(
        f"{CONVERSATIONS}/{thread}", headers=rename, json={"title": "Luật chuyển tiếp"}
    )
    assert renamed.status_code == 200 and renamed.json()["title"] == "Luật chuyển tiếp"
    foreign = client.patch(
        f"{CONVERSATIONS}/{thread}", headers=_key(other), json={"title": "x"}
    )
    assert foreign.status_code == 404
    personal = client.patch(
        f"{CONVERSATIONS}/{thread}",
        headers=_key(owner),
        json={"title": "specimen@example.invalid"},
    )
    assert personal.status_code == 422
    assert client.get(f"{CONVERSATIONS}/{thread}", headers=owner).json()["title"] == (
        "Luật chuyển tiếp"
    )

    assert (
        client.delete(f"{CONVERSATIONS}/{thread}", headers=_key(other)).status_code
        == 404
    )
    delete = _key(owner)
    gone = client.delete(f"{CONVERSATIONS}/{thread}", headers=delete)
    assert gone.status_code == 200 and gone.json() == {"id": thread}
    again = client.delete(f"{CONVERSATIONS}/{thread}", headers=delete)
    assert again.status_code == 200 and again.json() == gone.json()  # replayed
    assert client.get(f"{CONVERSATIONS}/{thread}", headers=owner).status_code == 404
    assert client.get(CONVERSATIONS, headers=owner).json() == {"conversations": []}
    assert not db.exec(select(ChatTurn).where(ChatTurn.session_id == thread)).all()
