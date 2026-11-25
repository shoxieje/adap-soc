"""Store traced runs and nested observe() spans in trace and trace_span."""

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f2a3b4c5d6e7"
down_revision = "e1f2a3b4c5d6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "trace",
        sa.Column("trace_id", sqlmodel.AutoString(length=32), primary_key=True),
        sa.Column("name", sqlmodel.AutoString(length=64), nullable=False),
        sa.Column("subject_id", sqlmodel.AutoString(length=64), nullable=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("user.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.Column("llm_ms", sa.Float(), nullable=False),
        sa.Column("tool_ms", sa.Float(), nullable=False),
        sa.Column("outcome", sqlmodel.AutoString(length=32), nullable=True),
        sa.Column("spans", sa.Integer(), nullable=False),
        sa.Column("tokens_in", sa.Integer(), nullable=False),
        sa.Column("tokens_out", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        sa.Column("unpriced", sa.Integer(), nullable=False),
    )
    op.create_index("ix_trace_name", "trace", ["name"])
    op.create_index("ix_trace_subject_id", "trace", ["subject_id"])
    op.create_index("ix_trace_user_id", "trace", ["user_id"])
    op.create_index("ix_trace_started_at", "trace", ["started_at"])

    op.create_table(
        "trace_span",
        sa.Column("id", sqlmodel.AutoString(length=16), primary_key=True),
        sa.Column(
            "trace_id",
            sqlmodel.AutoString(length=32),
            sa.ForeignKey("trace.trace_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("parent_id", sqlmodel.AutoString(length=16), nullable=True),
        sa.Column("name", sqlmodel.AutoString(length=64), nullable=False),
        sa.Column("kind", sqlmodel.AutoString(length=16), nullable=False),
        sa.Column("start_ms", sa.Float(), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.Column("status", sqlmodel.AutoString(length=16), nullable=False),
        sa.Column("model", sqlmodel.AutoString(length=64), nullable=True),
        sa.Column("tokens_in", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tokens_out", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Float(), nullable=True),
        sa.Column("attrs", postgresql.JSONB(), nullable=False),
    )
    op.create_index("ix_trace_span_trace_id", "trace_span", ["trace_id"])


def downgrade() -> None:
    op.drop_table("trace_span")
    op.drop_table("trace")
