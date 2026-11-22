"""Add the alert table: T1 alerts of the AML replay, one set per replay run

Revision ID: 6d1f0a2b9c31
Revises: 5c2e8a7d4b19
Create Date: 2026-11-22 13:00:00.000000

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "6d1f0a2b9c31"
down_revision = "5c2e8a7d4b19"
branch_labels = None
depends_on = None


def _str(n: int) -> sqlmodel.sql.sqltypes.AutoString:
    return sqlmodel.sql.sqltypes.AutoString(length=n)


def upgrade():
    op.create_table(
        "alert",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", _str(64), nullable=False),
        sa.Column("alert_id", _str(64), nullable=False),
        sa.Column("account_id", _str(64), nullable=False),
        sa.Column("counterparty_account_ids", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("window_start", sa.DateTime(), nullable=False),
        sa.Column("window_end", sa.DateTime(), nullable=False),
        sa.Column("opened_at", sa.DateTime(), nullable=False),
        sa.Column("transaction_ids", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("threshold", sa.Float(), nullable=True),
        sa.Column("velocity_rule_hits", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("explanation_ref", _str(128), nullable=True),
        sa.Column("explanation", postgresql.JSONB(), nullable=True),
        sa.Column("case_id", _str(64), nullable=True),
        sa.Column("flag", _str(16), nullable=True),
        sa.Column("error_reasons", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "alert_id"),
        sa.UniqueConstraint("run_id", "account_id", "window_start"),
    )


def downgrade():
    op.drop_table("alert")
