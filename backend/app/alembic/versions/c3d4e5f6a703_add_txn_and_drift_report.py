"""Add txn and drift_report tables for replayed transactions and daily PSI monitoring

Revision ID: c3d4e5f6a703
Revises: b2c3d4e5f602
Create Date: 2026-11-22 22:42:00.000000

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "c3d4e5f6a703"
down_revision = "b2c3d4e5f602"
branch_labels = None
depends_on = None


def _str(n: int) -> sqlmodel.sql.sqltypes.AutoString:
    return sqlmodel.sql.sqltypes.AutoString(length=n)


def upgrade():
    op.create_table(
        "txn",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", _str(64), nullable=False),
        sa.Column("txn_id", _str(32), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("from_account", _str(64), nullable=False),
        sa.Column("to_account", _str(64), nullable=False),
        sa.Column("amount_paid", sa.Numeric(precision=24, scale=6), nullable=False),
        sa.Column("payment_currency", _str(32), nullable=False),
        sa.Column("amount_received", sa.Numeric(precision=24, scale=6), nullable=False),
        sa.Column("receiving_currency", _str(32), nullable=False),
        sa.Column("payment_format", _str(32), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "txn_id"),
    )
    op.create_index("ix_txn_run_at", "txn", ["run_id", "at"], unique=False)
    op.create_index(
        "ix_txn_run_from_at", "txn", ["run_id", "from_account", "at"], unique=False
    )
    op.create_index(
        "ix_txn_run_to_at", "txn", ["run_id", "to_account", "at"], unique=False
    )

    op.create_table(
        "drift_report",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", _str(64), nullable=False),
        sa.Column("window_start", sa.DateTime(), nullable=False),
        sa.Column("window_end", sa.DateTime(), nullable=False),
        sa.Column("txn_count", sa.Integer(), nullable=False),
        sa.Column("alert_count", sa.Integer(), nullable=False),
        sa.Column("alert_rate", sa.Float(), nullable=False),
        sa.Column("score_psi", sa.Float(), nullable=False),
        sa.Column("feature_psi", postgresql.JSONB(), nullable=False),
        sa.Column("flagged", sa.Boolean(), nullable=False),
        sa.Column("baseline_day", sa.Date(), nullable=True),
        sa.Column("bin_profile", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "window_start"),
    )


def downgrade():
    op.drop_table("drift_report")
    op.drop_index("ix_txn_run_to_at", table_name="txn")
    op.drop_index("ix_txn_run_from_at", table_name="txn")
    op.drop_index("ix_txn_run_at", table_name="txn")
    op.drop_table("txn")
