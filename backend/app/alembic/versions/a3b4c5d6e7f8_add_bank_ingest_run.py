"""Add bank_ingest_run table to track live CSV ingest and normalization."""

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a3b4c5d6e7f8"
down_revision = "f2a3b4c5d6e7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "bank_ingest_run",
        sa.Column("run_id", sqlmodel.AutoString(length=64), primary_key=True),
        sa.Column("status", sqlmodel.AutoString(length=16), nullable=False),
        sa.Column("stage", sqlmodel.AutoString(length=32), nullable=False),
        sa.Column("source_name", sqlmodel.AutoString(length=128), nullable=False),
        sa.Column("raw_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ingested_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tail_dropped", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_accounts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("onboarded_bound", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "background_accounts", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("spare_slots", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("currencies", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "fx_version",
            sqlmodel.AutoString(length=32),
            nullable=False,
            server_default="fx_v1",
        ),
        sa.Column(
            "fx_base",
            sqlmodel.AutoString(length=16),
            nullable=False,
            server_default="USD",
        ),
        sa.Column(
            "day_stats",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error", sqlmodel.AutoString(length=1024), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("bank_ingest_run")
