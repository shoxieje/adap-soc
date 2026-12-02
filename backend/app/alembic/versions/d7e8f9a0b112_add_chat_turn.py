"""One row per answered copilot turn, what the UI needs to redraw it, and the reviewer's
feedback on it: chat_turn."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "d7e8f9a0b112"
down_revision = "b4c5d6e7f809"
branch_labels = None
depends_on = None


def upgrade() -> None:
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
    for column in ("session_id", "reviewer_id", "guardrail_category", "created_at"):
        op.create_index(f"ix_chat_turn_{column}", "chat_turn", [column])


def downgrade() -> None:
    for column in ("session_id", "reviewer_id", "guardrail_category", "created_at"):
        op.drop_index(f"ix_chat_turn_{column}", table_name="chat_turn")
    op.drop_table("chat_turn")
