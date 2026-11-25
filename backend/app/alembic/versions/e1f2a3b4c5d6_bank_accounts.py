"""The demo bank: one account per IBM AML account, and the file's transactions."""

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision = "e1f2a3b4c5d6"
down_revision = "d1e2f3a4b537"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "bank_account",
        sa.Column("account_id", sqlmodel.AutoString(length=64), primary_key=True),
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("user.id", ondelete="SET NULL"),
            nullable=True,
            unique=True,
        ),
        sa.Column("hold_order", sa.Integer(), nullable=True, unique=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "bank_transaction",
        sa.Column("txn_id", sa.BigInteger(), primary_key=True),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("from_account", sqlmodel.AutoString(length=64), nullable=False),
        sa.Column("to_account", sqlmodel.AutoString(length=64), nullable=False),
        sa.Column("amount_paid", sa.Numeric(24, 6), nullable=False),
        sa.Column("payment_currency", sqlmodel.AutoString(length=32), nullable=False),
        sa.Column("amount_received", sa.Numeric(24, 6), nullable=False),
        sa.Column("receiving_currency", sqlmodel.AutoString(length=32), nullable=False),
        sa.Column("payment_format", sqlmodel.AutoString(length=32), nullable=False),
    )
    op.create_index("ix_bank_transaction_at", "bank_transaction", ["at"])
    op.create_index(
        "ix_bank_transaction_from_at", "bank_transaction", ["from_account", "at"]
    )
    op.create_index(
        "ix_bank_transaction_to_at", "bank_transaction", ["to_account", "at"]
    )


def downgrade() -> None:
    op.drop_table("bank_transaction")
    op.drop_table("bank_account")
