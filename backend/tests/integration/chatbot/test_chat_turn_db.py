"""`chat_turn` on Postgres: the migration, its checks, the reviewer link, and the turn
layer's writes committed by the caller."""

import uuid
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col

from app.chatbot.turns import REDACTED, save_feedback, save_turn
from app.core.db import engine
from app.models import ChatTurn, User
from tests.integration.utils.user import create_random_user

BACKEND = Path(__file__).resolve().parents[3]
BEFORE = "d7e8f9a0b112"  # the prior head this migration follows
COLUMNS = {
    "message_id",
    "session_id",
    "reviewer_id",
    "role",
    "guardrail_allowed",
    "guardrail_category",
    "response_status",
    "stop_reason",
    "tools_called",
    "output_guardrail_passed",
    "output_guardrail_issues",
    "question",
    "answer_markdown",
    "blocks",
    "citations",
    "followups",
    "scope",
    "latency_ms",
    "feedback_rating",
    "feedback_comment",
    "feedback_at",
    "created_at",
    "trace_id",
    "pii_redacted",
}


def _turn(message_id: str, reviewer: uuid.UUID, **change: Any) -> dict[str, Any]:
    return {
        "message_id": message_id,
        "session_id": "it-audit",
        "guardrail_allowed": True,
        "guardrail_category": "allowed",
        "stop_reason": "answered",
        "response_status": "ok",
        "tools_called": [{"name": "get_aml_summary", "status": "ok", "latency_ms": 9}],
        "output_guardrail_passed": True,
        "output_guardrail_issues": [],
        "question": "Có bao nhiêu cảnh báo?",
        "answer_markdown": "Có 16 cảnh báo.",
        "blocks": [],
        "citations": [],
        "followups": [],
        "scope": None,
        "latency_ms": 30,
        "reviewer_id": reviewer,
        "trace_id": "t1",
        **change,
    }


@pytest.fixture
def reviewers(db: Session) -> Generator[tuple[User, User]]:
    first, second = create_random_user(db), create_random_user(db)
    yield first, second
    db.rollback()
    db.connection().execute(
        delete(ChatTurn).where(col(ChatTurn.session_id) == "it-audit")
    )
    db.commit()


def test_the_table_has_the_agreed_columns() -> None:
    columns = {c["name"] for c in inspect(engine).get_columns("chat_turn")}
    assert columns == COLUMNS


def test_a_turn_and_its_feedback_are_stored(
    db: Session, reviewers: tuple[User, User]
) -> None:
    owner, other = reviewers
    save_turn(db, **_turn("it-m1", owner.id))
    db.commit()
    row = db.get(ChatTurn, "it-m1")
    assert row is not None
    assert (row.role, row.reviewer_id, row.trace_id, row.pii_redacted) == (
        "reviewer",
        owner.id,
        "t1",
        False,
    )
    assert row.created_at is not None

    assert save_feedback(db, "it-m1", other.id, "up", None) == "not_found"
    assert save_feedback(db, "it-nope", owner.id, "up", None) == "not_found"
    assert save_feedback(db, "it-m1", owner.id, "down", "gọi 0912345678") == "saved"
    db.commit()
    db.refresh(row)
    assert (row.feedback_rating, row.feedback_comment) == ("down", REDACTED)
    assert row.feedback_at is not None and row.pii_redacted is True


def test_a_masked_cluster_id_is_stored_as_written(
    db: Session, reviewers: tuple[User, User]
) -> None:
    owner, _ = reviewers
    answer = "Cụm •••••••••660 có 2 cảnh báo đang mở."
    save_turn(db, **_turn("it-m5", owner.id, answer_markdown=answer))
    db.commit()
    stored = (
        db.connection()
        .execute(
            text(
                "SELECT answer_markdown, pii_redacted FROM chat_turn "
                "WHERE message_id = 'it-m5'"
            )
        )
        .one()
    )
    assert tuple(stored) == (answer, False)


def test_personal_data_in_the_answer_never_reaches_the_table(
    db: Session, reviewers: tuple[User, User]
) -> None:
    owner, _ = reviewers
    save_turn(
        db, **_turn("it-m2", owner.id, answer_markdown="Liên hệ a.b@example.invalid")
    )
    db.commit()
    stored = (
        db.connection()
        .execute(
            text(
                "SELECT answer_markdown, pii_redacted FROM chat_turn "
                "WHERE message_id = 'it-m2'"
            )
        )
        .one()
    )
    assert tuple(stored) == (REDACTED, True)


@pytest.mark.parametrize(
    ("column", "value"),
    [("role", "admin"), ("response_status", "maybe"), ("feedback_rating", "meh")],
)
def test_the_checks_refuse_other_values(
    db: Session, reviewers: tuple[User, User], column: str, value: str
) -> None:
    owner, _ = reviewers
    save_turn(db, **_turn("it-m3", owner.id))
    db.commit()
    with pytest.raises(IntegrityError):
        db.connection().execute(
            text(f"UPDATE chat_turn SET {column} = :v WHERE message_id = 'it-m3'"),
            {"v": value},
        )
    db.rollback()


def test_deleting_the_reviewer_keeps_the_row_without_them(
    db: Session, reviewers: tuple[User, User]
) -> None:
    owner_id = reviewers[0].id  # read before the row goes
    save_turn(db, **_turn("it-m4", owner_id))
    db.commit()
    db.connection().execute(delete(User).where(col(User.id) == owner_id))
    db.commit()
    db.expunge_all()
    row = db.get(ChatTurn, "it-m4")
    assert row is not None and row.reviewer_id is None
    assert save_feedback(db, "it-m4", owner_id, "up", None) == "not_found"


def _alembic() -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "app" / "alembic"))
    return config


def test_the_migration_goes_down_and_up(db: Session) -> None:
    db.commit()
    db.close()
    command.downgrade(_alembic(), BEFORE)
    inspector = inspect(engine)
    names = set(inspector.get_table_names())
    assert "chat_turn" not in names and "chat_conversation" in names
    assert {"chatbot_audit_logs", "legal_document", "legal_article"} <= names
    assert {c["name"] for c in inspector.get_columns("chat_conversation")} == {
        "owner_id",
        "session_id",
        "context",
    }
    command.upgrade(_alembic(), "head")
    inspector = inspect(engine)
    names = set(inspector.get_table_names())
    assert "chat_turn" in names
    assert {"chatbot_audit_logs", "legal_document", "legal_article"}.isdisjoint(names)
    assert {c["name"] for c in inspector.get_columns("chat_conversation")} == {
        "owner_id",
        "session_id",
        "context",
        "turns",
        "title",
        "created_at",
        "updated_at",
    }
