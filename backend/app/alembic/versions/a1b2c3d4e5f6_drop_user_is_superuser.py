"""Drop user.is_superuser: one staff role, every reviewer can do everything staff do."""

import sqlalchemy as sa
from alembic import op

revision = "a1b2c3d4e5f6"
down_revision = "e8f9a0b1c213"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("user", "is_superuser")


def downgrade() -> None:
    op.add_column(
        "user",
        sa.Column(
            "is_superuser", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
