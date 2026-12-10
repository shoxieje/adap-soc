"""Store the colour flash sequence drawn for each liveness session (D-045)."""

import sqlalchemy as sa
from alembic import op

revision = "a7b8c9d0e1f2"
down_revision = "d1e2f3a4b5c6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Sessions opened before the flash step have no sequence; they are all consumed or expired.
    op.add_column(
        "livenesssession",
        sa.Column("flash", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )
    op.alter_column("livenesssession", "flash", server_default=None)


def downgrade() -> None:
    op.drop_column("livenesssession", "flash")
