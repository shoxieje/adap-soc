"""Add chat_turn and conversation history fields; drop chatbot_audit_logs and legal tables."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "e8f9a0b1c213"
down_revision = "d7e8f9a0b112"
branch_labels = None
depends_on = None

_AUDIT_INDEX_COLUMNS = ("session_id", "reviewer_id", "guardrail_category", "created_at")
_TURN_INDEX_COLUMNS = ("session_id", "reviewer_id", "guardrail_category", "created_at")


def upgrade() -> None:
    for column in _AUDIT_INDEX_COLUMNS:
        op.drop_index(
            f"ix_chatbot_audit_logs_{column}", table_name="chatbot_audit_logs"
        )
    op.drop_table("chatbot_audit_logs")

    op.drop_index("ix_legal_article_doc_id", table_name="legal_article")
    op.drop_table("legal_article")
    op.drop_table("legal_document")

    op.add_column(
        "chat_conversation",
        sa.Column("turns", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "chat_conversation",
        sa.Column("title", sa.String(120), nullable=True),
    )
    op.add_column(
        "chat_conversation",
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.add_column(
        "chat_conversation",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "ix_chat_conversation_owner_updated",
        "chat_conversation",
        ["owner_id", "updated_at"],
    )

    op.create_table(
        "chat_turn",
        sa.Column("message_id", sa.String(64), primary_key=True),
        sa.Column("session_id", sa.String(64), nullable=False),
        sa.Column(
            "reviewer_id",
            sa.Uuid(),
            sa.ForeignKey("user.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "role", sa.String(16), nullable=False, server_default=sa.text("'reviewer'")
        ),
        sa.Column("guardrail_allowed", sa.Boolean(), nullable=False),
        sa.Column("guardrail_category", sa.String(64), nullable=False),
        sa.Column("response_status", sa.String(16), nullable=False),
        sa.Column("stop_reason", sa.String(16), nullable=False),
        sa.Column(
            "tools_called", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column(
            "output_guardrail_passed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "output_guardrail_issues",
            JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer_markdown", sa.Text(), nullable=False),
        sa.Column(
            "blocks", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column(
            "citations", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column(
            "followups", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column("scope", JSONB, nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("trace_id", sa.String(32), nullable=False),
        sa.Column(
            "pii_redacted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("feedback_rating", sa.String(8), nullable=True),
        sa.Column("feedback_comment", sa.Text(), nullable=True),
        sa.Column("feedback_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("role = 'reviewer'", name="ck_chat_turn_role"),
        sa.CheckConstraint(
            "response_status IN ('ok', 'empty', 'refused', 'error')",
            name="ck_chat_turn_response_status",
        ),
        sa.CheckConstraint(
            "stop_reason IN ('blocked', 'declined', 'answered', 'step_cap', 'fallback')",
            name="ck_chat_turn_stop_reason",
        ),
        sa.CheckConstraint(
            "feedback_rating IN ('up', 'down')",
            name="ck_chat_turn_feedback_rating",
        ),
    )
    for column in _TURN_INDEX_COLUMNS:
        op.create_index(f"ix_chat_turn_{column}", "chat_turn", [column])


def downgrade() -> None:
    for column in _TURN_INDEX_COLUMNS:
        op.drop_index(f"ix_chat_turn_{column}", table_name="chat_turn")
    op.drop_table("chat_turn")

    op.drop_index("ix_chat_conversation_owner_updated", table_name="chat_conversation")
    op.drop_column("chat_conversation", "updated_at")
    op.drop_column("chat_conversation", "created_at")
    op.drop_column("chat_conversation", "title")
    op.drop_column("chat_conversation", "turns")

    op.create_table(
        "legal_document",
        sa.Column("doc_id", sa.String(32), primary_key=True),
        sa.Column("doc_number", sa.String(64), nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("issuer", sa.String(128), nullable=False),
        sa.Column("issued", sa.Date(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("status_note", sa.String(1024), nullable=True),
        sa.Column("amended_by", sa.String(256), nullable=True),
        sa.Column("replaced", sa.String(256), nullable=True),
        sa.Column("url", sa.String(1024), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "legal_article",
        sa.Column("ref", sa.String(64), primary_key=True),
        sa.Column(
            "doc_id",
            sa.String(32),
            sa.ForeignKey("legal_document.doc_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("article", sa.String(8), nullable=False),
        sa.Column("clause", sa.String(8), nullable=True),
        sa.Column("point", sa.String(4), nullable=True),
        sa.Column("heading", sa.String(512), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("version_label", sa.String(128), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
    )
    op.create_index("ix_legal_article_doc_id", "legal_article", ["doc_id"])

    op.create_table(
        "chatbot_audit_logs",
        sa.Column("message_id", sa.String(64), primary_key=True),
        sa.Column("session_id", sa.String(64), nullable=False),
        sa.Column(
            "reviewer_id",
            sa.Uuid(),
            sa.ForeignKey("user.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "role", sa.String(16), nullable=False, server_default=sa.text("'reviewer'")
        ),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("guardrail_allowed", sa.Boolean(), nullable=False),
        sa.Column("guardrail_category", sa.String(64), nullable=False),
        sa.Column("response_status", sa.String(16), nullable=False),
        sa.Column(
            "tools_called", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column(
            "output_guardrail_passed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "output_guardrail_issues",
            JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("answer_markdown", sa.Text(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("trace_id", sa.String(32), nullable=True),
        sa.Column(
            "pii_redacted", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("feedback_rating", sa.String(8), nullable=True),
        sa.Column("feedback_comment", sa.Text(), nullable=True),
        sa.Column("feedback_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("role = 'reviewer'", name="ck_chatbot_audit_logs_role"),
        sa.CheckConstraint(
            "response_status IN ('ok', 'empty', 'refused', 'error')",
            name="ck_chatbot_audit_logs_response_status",
        ),
        sa.CheckConstraint(
            "feedback_rating IN ('up', 'down')",
            name="ck_chatbot_audit_logs_feedback_rating",
        ),
    )
    for column in _AUDIT_INDEX_COLUMNS:
        op.create_index(
            f"ix_chatbot_audit_logs_{column}", "chatbot_audit_logs", [column]
        )
