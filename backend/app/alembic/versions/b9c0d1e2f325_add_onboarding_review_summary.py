"""Persist the guarded onboarding explanation on the staff review case."""

import sqlalchemy as sa
from alembic import op

revision = "b9c0d1e2f325"
down_revision = "a8b9c0d1e214"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "review_case",
        sa.Column("onboarding_summary", sa.String(length=4096), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("review_case", "onboarding_summary")
