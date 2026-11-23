"""Store a prewritten retake hint key with the onboarding session."""

import sqlalchemy as sa
from alembic import op

revision = "f6a7b8c9d013"
down_revision = "e5f6a7b8c905"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "onboarding_session", sa.Column("retake_hint", sa.String(length=16), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("onboarding_session", "retake_hint")
