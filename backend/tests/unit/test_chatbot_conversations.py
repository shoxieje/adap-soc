"""`app.chatbot.conversations`: a stored turn redraws in the `POST /chat` shape, and every
read and write is the owner's own. A fake session; no database (the Postgres behaviour is
`tests/integration/test_chatbot.py`)."""

import uuid
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy.dialects import postgresql
from sqlmodel import Session

from app.chatbot import conversations as c
from app.models import ChatConversation, ChatTurn

OWNER = uuid.UUID("00000000-0000-4000-8000-000000000001")
OTHER = uuid.UUID("00000000-0000-4000-8000-000000000002")
PG = postgresql.dialect()  # type: ignore[no-untyped-call]


def _conversation(owner: uuid.UUID = OWNER, **change: Any) -> ChatConversation:
    base: dict[str, Any] = {
        "owner_id": owner,
        "session_id": "s-1",
        "context": {},
        "turns": 2,
        "title": "Cảnh báo ngày 2022-09-09",
        "updated_at": datetime(2026, 12, 2, 9, tzinfo=UTC),
    }
    return ChatConversation(**{**base, **change})


def _turn(**change: Any) -> ChatTurn:
    base: dict[str, Any] = {
        "message_id": "m-1",
        "session_id": "s-1",
        "reviewer_id": OWNER,
        "guardrail_allowed": True,
        "guardrail_category": "allowed",
        "response_status": "ok",
        "stop_reason": "answered",
        "tools_called": [{"name": "get_aml_summary", "status": "ok", "latency_ms": 12}],
        "question": "Có bao nhiêu cảnh báo?",
        "answer_markdown": "Có 16 cảnh báo.",
        "blocks": [
            {
                "kind": "kpi",
                "title": "Cảnh báo",
                "items": [{"label": "Mở", "value": 16, "format": "int"}],
            }
        ],
        "citations": [
            {
                "source_type": "db_analytics",
                "source_id": "get_aml_summary",
                "label": "Tóm tắt",
                "reference": "get_aml_summary",
            }
        ],
        "followups": [{"label": "Xu hướng", "query": "Xu hướng 7 ngày"}],
        "scope": {"run_id": "r1", "calendar_mode": "file"},
        "latency_ms": 40,
        "trace_id": "t1",
    }
    return ChatTurn(**{**base, **change})


class FakeSession:
    """Conversations by (owner, id); records every statement it runs."""

    def __init__(
        self, *rows: ChatConversation, turns: tuple[ChatTurn, ...] = ()
    ) -> None:
        self.rows = {(row.owner_id, row.session_id): row for row in rows}
        self.turns = turns
        self.statements: list[Any] = []
        self.deleted: list[ChatConversation] = []

    def get(self, _model: type, key: tuple[uuid.UUID, str]) -> ChatConversation | None:
        return self.rows.get(key)

    def exec(self, statement: Any) -> Any:
        self.statements.append(statement)
        session = self

        class Result:
            def all(self) -> list[Any]:
                return list(session.turns) or list(session.rows.values())

        return Result()

    def add(self, _row: object) -> None:
        pass

    def delete(self, row: ChatConversation) -> None:
        self.deleted.append(row)

    def flush(self) -> None:
        pass

    def commit(self) -> None:
        raise AssertionError("the conversation layer must not commit")


def _params(statement: Any) -> dict[str, Any]:
    return dict(statement.compile(dialect=PG).params)


def test_a_stored_turn_redraws_as_the_chat_response() -> None:
    view = c.turn_view(_turn(feedback_rating="down", feedback_comment="Sai số"))
    assert view.question == "Có bao nhiêu cảnh báo?"
    response = view.response
    assert (response.message_id, response.status) == ("m-1", "ok")
    assert response.answer_markdown == "Có 16 cảnh báo."
    assert response.blocks[0].kind == "kpi"
    assert response.citations[0].source_id == "get_aml_summary"
    assert response.followups[0].query == "Xu hướng 7 ngày"
    assert response.scope is not None and response.scope.run_id == "r1"
    assert response.tools_called[0].name == "get_aml_summary"
    assert view.feedback is not None and view.feedback.rating == "down"
    assert c.turn_view(_turn()).feedback is None


def test_the_list_asks_for_the_owners_conversations_with_turns() -> None:
    fake = FakeSession(_conversation())
    listed = c.list_conversations(cast(Session, fake), OWNER)
    assert [(s.id, s.title, s.turn_count) for s in listed] == [
        ("s-1", "Cảnh báo ngày 2022-09-09", 2)
    ]
    sql = str(fake.statements[0].compile(dialect=PG))
    assert "chat_conversation.owner_id = " in sql
    assert "chat_conversation.turns > " in sql
    assert "ORDER BY chat_conversation.updated_at DESC" in sql
    assert OWNER in _params(fake.statements[0]).values()


def test_an_untitled_conversation_lists_under_a_placeholder() -> None:
    fake = FakeSession(_conversation(title=None))
    assert c.list_conversations(cast(Session, fake), OWNER)[0].title == c.UNTITLED


def test_reading_returns_the_owners_turns_in_order() -> None:
    fake = FakeSession(_conversation(), turns=(_turn(), _turn(message_id="m-2")))
    found = c.read_conversation_turns(cast(Session, fake), OWNER, "s-1")
    assert found is not None
    assert [t.response.message_id for t in found.turns] == ["m-1", "m-2"]
    sql = str(fake.statements[0].compile(dialect=PG))
    assert "chat_turn.reviewer_id = " in sql and "chat_turn.session_id = " in sql
    assert "ORDER BY chat_turn.created_at" in sql
    assert OWNER in _params(fake.statements[0]).values()


def test_another_reviewers_conversation_is_not_found() -> None:
    fake = FakeSession(_conversation(owner=OTHER))
    session = cast(Session, fake)
    assert c.read_conversation_turns(session, OWNER, "s-1") is None
    assert c.rename_conversation(session, OWNER, "s-1", "Mới") is None
    assert c.delete_conversation(session, OWNER, "s-1") is False
    assert fake.statements == [] and fake.deleted == []
    assert fake.rows[(OTHER, "s-1")].title == "Cảnh báo ngày 2022-09-09"


def test_a_conversation_with_no_saved_turn_is_not_found() -> None:
    fake = FakeSession(_conversation(turns=0))
    assert c.read_conversation_turns(cast(Session, fake), OWNER, "s-1") is None


def test_rename_sets_the_title_on_one_line() -> None:
    fake = FakeSession(_conversation())
    renamed = c.rename_conversation(cast(Session, fake), OWNER, "s-1", "  Luật \n T1 ")
    assert renamed is not None and renamed.title == "Luật T1"
    assert fake.rows[(OWNER, "s-1")].title == "Luật T1"


def test_delete_removes_the_owners_turns_and_the_conversation() -> None:
    fake = FakeSession(_conversation())
    assert c.delete_conversation(cast(Session, fake), OWNER, "s-1") is True
    (statement,) = fake.statements
    sql = str(statement.compile(dialect=PG))
    assert sql.startswith("DELETE FROM chat_turn")
    assert "chat_turn.reviewer_id = " in sql and "chat_turn.session_id = " in sql
    assert OWNER in _params(statement).values()
    assert fake.deleted == [fake.rows[(OWNER, "s-1")]]
