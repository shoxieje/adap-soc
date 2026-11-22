"""Drift against the train days: drop the per-run baseline columns and the unused txn table

Revision ID: d4e5f6a7b804
Revises: c3d4e5f6a703
Create Date: 2026-11-23 10:00:00.000000

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "d4e5f6a7b804"
down_revision = "c3d4e5f6a703"
branch_labels = None
depends_on = None


def _str(n: int) -> sqlmodel.sql.sqltypes.AutoString:
    return sqlmodel.sql.sqltypes.AutoString(length=n)


def upgrade():
    op.drop_column("drift_report", "bin_profile")
    op.drop_column("drift_report", "baseline_day")
    op.alter_column("drift_report", "score_psi", nullable=True)
    op.drop_table("txn")  # its indexes go with it


def downgrade():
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
    op.create_index("ix_txn_run_at", "txn", ["run_id", "at"])
    op.create_index("ix_txn_run_from_at", "txn", ["run_id", "from_account", "at"])
    op.create_index("ix_txn_run_to_at", "txn", ["run_id", "to_account", "at"])
    op.execute("UPDATE drift_report SET score_psi = 0 WHERE score_psi IS NULL")
    op.alter_column("drift_report", "score_psi", nullable=False)
    op.add_column("drift_report", sa.Column("baseline_day", sa.Date(), nullable=True))
    op.add_column(
        "drift_report",
        sa.Column(
            "bin_profile",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
