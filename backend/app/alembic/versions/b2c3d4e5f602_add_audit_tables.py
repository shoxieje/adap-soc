"""Add audit_payload and audit_event tables (tamper-evident hash chain)

Revision ID: b2c3d4e5f602
Revises: a1b2c3d4e501
Create Date: 2026-11-22 22:35:00.000000

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "b2c3d4e5f602"
down_revision = "a1b2c3d4e501"
branch_labels = None
depends_on = None


def _str(n: int) -> sqlmodel.sql.sqltypes.AutoString:
    return sqlmodel.sql.sqltypes.AutoString(length=n)


def upgrade():
    op.create_table(
        "audit_payload",
        sa.Column("payload_ref", _str(64), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=True),
        sa.Column("erased_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("payload_ref"),
    )
    op.create_table(
        "audit_event",
        sa.Column("seq", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor", _str(64), nullable=False),
        sa.Column("type", _str(64), nullable=False),
        sa.Column("payload_ref", _str(64), nullable=False),
        sa.Column("payload_hash", _str(64), nullable=False),
        sa.Column("trace_id", _str(32), nullable=True),
        sa.Column("prev_hash", _str(64), nullable=False),
        sa.Column("hash", _str(64), nullable=False),
        sa.ForeignKeyConstraint(["payload_ref"], ["audit_payload.payload_ref"]),
        sa.PrimaryKeyConstraint("seq"),
        sa.UniqueConstraint("payload_ref"),
    )
    op.create_index(
        "ix_audit_event_trace_id", "audit_event", ["trace_id"], unique=False
    )


def downgrade():
    op.drop_index("ix_audit_event_trace_id", table_name="audit_event")
    op.drop_table("audit_event")
    op.drop_table("audit_payload")
