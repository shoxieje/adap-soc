"""Persist capture admission feedback and explicit requests for human review."""

import sqlalchemy as sa
from alembic import op

revision = "a3d7e9f12004"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("capture", sa.Column("admission", sa.JSON(), nullable=True))
    op.add_column(
        "onboarding_session",
        sa.Column(
            "review_requested", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )


def downgrade() -> None:
    op.drop_column("onboarding_session", "review_requested")
    op.drop_column("capture", "admission")
