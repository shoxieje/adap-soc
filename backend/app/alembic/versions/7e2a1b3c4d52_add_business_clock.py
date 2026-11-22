"""Add business_clock: one row per AML replay run, the day it has played and its date offset

Revision ID: 7e2a1b3c4d52
Revises: 6d1f0a2b9c31
Create Date: 2026-11-22 14:00:00.000000

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

# revision identifiers, used by Alembic.
revision = "7e2a1b3c4d52"
down_revision = "6d1f0a2b9c31"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "business_clock",
        sa.Column("run_id", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("offset_days", sa.Integer(), nullable=False),
        sa.Column("last_day", sa.Date(), nullable=True),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("advanced_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("run_id"),
    )
    op.create_index(
        "ix_business_clock_one_current",
        "business_clock",
        ["is_current"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )


def downgrade():
    op.drop_index("ix_business_clock_one_current", table_name="business_clock")
    op.drop_table("business_clock")
