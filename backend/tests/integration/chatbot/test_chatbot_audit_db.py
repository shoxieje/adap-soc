"""`chatbot_audit_logs` on Postgres: the migration, its checks, the reviewer link, and the
audit layer's writes committed by the caller."""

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

from app.chatbot.audit import REDACTED, save_audit_log, save_feedback
from app.chatbot.legal_corpus import seed_legal_corpus
from app.core.db import engine
from app.models import ChatbotAuditLog, User
from tests.integration.utils.user import create_random_user

BACKEND = Path(__file__).resolve().parents[3]
BEFORE = "c6d7e8f9a011"  # the legal tables, the head this migration follows
COLUMNS = {
    "message_id",
    "session_id",
    "reviewer_id",
    "role",
    "query",
    "guardrail_allowed",
    "guardrail_category",
    "response_status",
    "tools_called",
    "output_guardrail_passed",
    "output_guardrail_issues",
    "answer_markdown",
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
        "query": "Tóm tắt cảnh báo AML ngày 2022-09-07",
        "guardrail_allowed": True,
        "guardrail_category": "ALLOWED_DATA_SUMMARY",
        "response_status": "ok",
        "tools_called": [{"name": "get_aml_summary", "status": "ok", "latency_ms": 9}],
        "output_guardrail_passed": True,
        "output_guardrail_issues": [],
        "answer_markdown": "Có 16 cảnh báo.",
        "latency_ms": 30,
        "reviewer_id": reviewer,
        **change,
    }


@pytest.fixture
def reviewers(db: Session) -> Generator[tuple[User, User]]:
    first, second = create_random_user(db), create_random_user(db)
    yield first, second
    db.rollback()
    db.connection().execute(
        delete(ChatbotAuditLog).where(col(ChatbotAuditLog.session_id) == "it-audit")
    )
    db.commit()


def test_the_table_has_the_agreed_columns() -> None:
    columns = {c["name"] for c in inspect(engine).get_columns("chatbot_audit_logs")}
    assert columns == COLUMNS


def test_a_turn_and_its_feedback_are_stored(
    db: Session, reviewers: tuple[User, User]
) -> None:
    owner, other = reviewers
    save_audit_log(db, **_turn("it-m1", owner.id, trace_id="t1"))
    db.commit()
    row = db.get(ChatbotAuditLog, "it-m1")
    assert row is not None
    assert (row.role, row.reviewer_id, row.trace_id, row.pii_redacted) == (
        "reviewer",
        owner.id,
        "t1",
        False,
    )
    assert row.created_at is not None

    assert save_feedback(db, "it-m1", other.id, "up", None) == "forbidden"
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
    save_audit_log(db, **_turn("it-m5", owner.id, answer_markdown=answer))
    db.commit()
    stored = (
        db.connection()
        .execute(
            text(
                "SELECT answer_markdown, pii_redacted FROM chatbot_audit_logs "
                "WHERE message_id = 'it-m5'"
            )
        )
        .one()
    )
    assert tuple(stored) == (answer, False)


def test_personal_data_never_reaches_the_table(
    db: Session, reviewers: tuple[User, User]
) -> None:
    owner, _ = reviewers
    save_audit_log(
        db, **_turn("it-m2", owner.id, query="Email của khách là a.b@example.invalid?")
    )
    db.commit()
    stored = (
        db.connection()
        .execute(
            text(
                "SELECT query, pii_redacted FROM chatbot_audit_logs WHERE message_id = 'it-m2'"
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
    save_audit_log(db, **_turn("it-m3", owner.id))
    db.commit()
    with pytest.raises(IntegrityError):
        db.connection().execute(
            text(
                f"UPDATE chatbot_audit_logs SET {column} = :v WHERE message_id = 'it-m3'"
            ),
            {"v": value},
        )
    db.rollback()


def test_deleting_the_reviewer_keeps_the_row_without_them(
    db: Session, reviewers: tuple[User, User]
) -> None:
    owner_id = reviewers[0].id  # read before the row goes
    save_audit_log(db, **_turn("it-m4", owner_id))
    db.commit()
    db.connection().execute(delete(User).where(col(User.id) == owner_id))
    db.commit()
    db.expunge_all()
    row = db.get(ChatbotAuditLog, "it-m4")
    assert row is not None and row.reviewer_id is None
    assert save_feedback(db, "it-m4", owner_id, "up", None) == "forbidden"


def _alembic() -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "app" / "alembic"))
    return config


def test_the_migration_goes_down_and_up(db: Session) -> None:
    db.commit()
    db.close()
    command.downgrade(_alembic(), BEFORE)
    names = set(inspect(engine).get_table_names())
    assert "chatbot_audit_logs" not in names and "legal_article" in names
    command.upgrade(_alembic(), "head")
    assert "chatbot_audit_logs" in set(inspect(engine).get_table_names())
    seed_legal_corpus(db)  # untouched by this downgrade; the seed changes nothing
    db.commit()
