"""Daily LLM spend, for the hard budget cap."""

import sqlalchemy as sa
from alembic import op

revision = "b4e8f0a21c35"
down_revision = "a3d7e9f12004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "llm_spend",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("calls", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_table("llm_spend")
