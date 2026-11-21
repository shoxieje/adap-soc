"""Face embeddings keyed by the liveness capture, not the check run (#9 enrols while it runs)

Revision ID: 5c2e8a7d4b19
Revises: 8b8feeec876a
Create Date: 2026-11-21 14:00:00.000000

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

# revision identifiers, used by Alembic.
revision = "5c2e8a7d4b19"
down_revision = "8b8feeec876a"
branch_labels = None
depends_on = None


def upgrade():
    # The table has had no writer until #9, so there are no rows to carry over.
    op.drop_constraint(
        "faceembedding_check_run_id_fkey", "faceembedding", type_="foreignkey"
    )
    op.drop_column("faceembedding", "check_run_id")
    op.add_column(
        "faceembedding",
        sa.Column(
            "capture_id", sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False
        ),
    )
    op.create_unique_constraint(
        "faceembedding_capture_id_model_version_key",
        "faceembedding",
        ["capture_id", "model_version"],
    )


def downgrade():
    # The rows cannot name the check run they came from: downgrade drops them.
    op.execute("DELETE FROM faceembedding")
    op.drop_constraint(
        "faceembedding_capture_id_model_version_key", "faceembedding", type_="unique"
    )
    op.drop_column("faceembedding", "capture_id")
    op.add_column(
        "faceembedding", sa.Column("check_run_id", sa.Uuid(), nullable=False)
    )
    op.create_foreign_key(
        "faceembedding_check_run_id_fkey",
        "faceembedding",
        "checkrun",
        ["check_run_id"],
        ["id"],
        ondelete="CASCADE",
    )
