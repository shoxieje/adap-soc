"""Count onboarding attempts by submission time, not wall or creation time."""

import sqlalchemy as sa
from alembic import op

revision = "c0d1e2f3a426"
down_revision = "b9c0d1e2f325"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "onboarding_session",
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.drop_index(
        "ix_onboarding_session_id_hash_created_at",
        table_name="onboarding_session",
    )
    op.create_index(
        "ix_onboarding_session_id_hash_submitted_at",
        "onboarding_session",
        ["id_number_hash", "submitted_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_onboarding_session_id_hash_submitted_at",
        table_name="onboarding_session",
    )
    op.create_index(
        "ix_onboarding_session_id_hash_created_at",
        "onboarding_session",
        ["id_number_hash", "created_at"],
    )
    op.drop_column("onboarding_session", "submitted_at")
