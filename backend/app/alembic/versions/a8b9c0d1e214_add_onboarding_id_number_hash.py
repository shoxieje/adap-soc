"""Index a keyed CCCD digest by session creation time for the 24h count."""

import sqlalchemy as sa
from alembic import op

revision = "a8b9c0d1e214"
down_revision = "f6a7b8c9d013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "onboarding_session",
        sa.Column("id_number_hash", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_onboarding_session_id_hash_created_at",
        "onboarding_session",
        ["id_number_hash", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_onboarding_session_id_hash_created_at", table_name="onboarding_session")
    op.drop_column("onboarding_session", "id_number_hash")
