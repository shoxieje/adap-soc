"""Add capture and liveness session (D-033, D-035)

Revision ID: 7d1c4e9b2a63
Revises: 3b7e2f1c9a40
Create Date: 2026-11-14 12:00:00.000000

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

# revision identifiers, used by Alembic.
revision = "7d1c4e9b2a63"
down_revision = "3b7e2f1c9a40"
branch_labels = None
depends_on = None

capturekind = sa.Enum("card_front", "card_back", "liveness", name="capturekind")


def upgrade():
    op.create_table(
        "capture",
        sa.Column("id", sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("kind", capturekind, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_capture_owner_id"), "capture", ["owner_id"])
    op.create_table(
        "livenesssession",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("challenge", sa.JSON(), nullable=False),
        sa.Column("cap_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "capture_id", sqlmodel.sql.sqltypes.AutoString(length=32), nullable=True
        ),
        sa.Column(
            "rejection", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_livenesssession_owner_id"), "livenesssession", ["owner_id"]
    )


def downgrade():
    op.drop_index(op.f("ix_livenesssession_owner_id"), table_name="livenesssession")
    op.drop_table("livenesssession")
    op.drop_index(op.f("ix_capture_owner_id"), table_name="capture")
    op.drop_table("capture")
    capturekind.drop(op.get_bind())
