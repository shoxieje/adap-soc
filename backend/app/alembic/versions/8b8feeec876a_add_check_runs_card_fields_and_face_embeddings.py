"""Add check runs, card fields and face embeddings (M1 data model)

Revision ID: 8b8feeec876a
Revises: 8e3b5d1f2c70
Create Date: 2026-11-21 10:02:51.726184

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op
from pgvector.sqlalchemy import Vector

# revision identifiers, used by Alembic.
revision = "8b8feeec876a"
down_revision = "8e3b5d1f2c70"
branch_labels = None
depends_on = None


def _str(length: int) -> sqlmodel.sql.sqltypes.AutoString:
    return sqlmodel.sql.sqltypes.AutoString(length=length)


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "checkrun",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("case_id", _str(64), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("source", _str(64), nullable=False),
        sa.Column("trace_id", _str(32), nullable=False),
        sa.Column("check_name", _str(32), nullable=False),
        sa.Column("input_refs", sa.JSON(), nullable=False),
        sa.Column("input_hash", _str(64), nullable=False),
        sa.Column("status", _str(16), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("direction", _str(24), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=True),
        sa.Column("grey_lo", sa.Float(), nullable=True),
        sa.Column("grey_hi", sa.Float(), nullable=True),
        sa.Column("hard_threshold", sa.Float(), nullable=True),
        sa.Column("reasons", sa.JSON(), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("model_version", _str(64), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("timings_ms", sa.JSON(), nullable=False),
        sa.Column("cold_start", sa.Boolean(), nullable=False),
        sa.Column("content_hash", _str(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_checkrun_case_id"), "checkrun", ["case_id"])
    op.create_index(op.f("ix_checkrun_owner_id"), "checkrun", ["owner_id"])
    op.create_index(op.f("ix_checkrun_trace_id"), "checkrun", ["trace_id"])
    op.create_table(
        "cardfield",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("case_id", _str(64), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("capture_id", _str(32), nullable=False),
        sa.Column("check_run_id", sa.Uuid(), nullable=False),
        sa.Column("field", _str(32), nullable=False),
        sa.Column("ocr_value", sa.LargeBinary(), nullable=False),
        sa.Column("ocr_confidence", sa.Float(), nullable=False),
        sa.Column("corrected_value", sa.LargeBinary(), nullable=True),
        sa.Column("corrected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["capture_id"], ["capture.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["check_run_id"], ["checkrun.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("check_run_id", "field"),
    )
    op.create_index(op.f("ix_cardfield_case_id"), "cardfield", ["case_id"])
    op.create_index(op.f("ix_cardfield_owner_id"), "cardfield", ["owner_id"])
    op.create_table(
        "faceembedding",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("case_id", _str(64), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("check_run_id", sa.Uuid(), nullable=False),
        sa.Column("source", _str(64), nullable=False),
        sa.Column("id_number_hash", _str(64), nullable=True),
        sa.Column("embedding", Vector(512), nullable=False),
        sa.Column("model_version", _str(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["check_run_id"], ["checkrun.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_faceembedding_case_id"), "faceembedding", ["case_id"])
    op.create_index(op.f("ix_faceembedding_owner_id"), "faceembedding", ["owner_id"])
    # exact search, no HNSW: see FaceEmbedding in app/models.py
    op.create_index(
        "ix_faceembedding_source_model", "faceembedding", ["source", "model_version"]
    )


def downgrade():
    op.drop_table("faceembedding")
    op.drop_table("cardfield")
    op.drop_table("checkrun")
    # the extension stays: other database objects may use it, and it is harmless
