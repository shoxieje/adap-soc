"""Record how each copilot turn ends."""

import sqlalchemy as sa
from alembic import op

revision = "e8f9a0b1c213"
down_revision = "d7e8f9a0b112"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chat_turn", sa.Column("stop_reason", sa.String(16)))
    op.create_check_constraint(
        "ck_chat_turn_stop_reason",
        "chat_turn",
        "stop_reason IN ('blocked', 'declined', 'answered', 'step_cap', 'fallback')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_chat_turn_stop_reason", "chat_turn", type_="check")
    op.drop_column("chat_turn", "stop_reason")
