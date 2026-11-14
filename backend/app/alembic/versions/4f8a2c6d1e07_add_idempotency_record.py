"""Add idempotency record (D-039)

Revision ID: 4f8a2c6d1e07
Revises: 7d1c4e9b2a63
Create Date: 2026-11-14 18:00:00.000000

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

# revision identifiers, used by Alembic.
revision = "4f8a2c6d1e07"
down_revision = "7d1c4e9b2a63"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "idempotencyrecord",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("scope", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("key", sqlmodel.sql.sqltypes.AutoString(length=128), nullable=False),
        sa.Column(
            "request_hash", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False
        ),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column("response", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("owner_id", "scope", "key"),
    )


def downgrade():
    op.drop_table("idempotencyrecord")
