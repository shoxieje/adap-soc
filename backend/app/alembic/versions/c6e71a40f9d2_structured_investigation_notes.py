"""Store structured investigator evidence.

Existing notes are regenerable from their alerts and are deleted on upgrade and downgrade.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "c6e71a40f9d2"
down_revision = "b4e8f0a21c35"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DELETE FROM investigation_note")
    op.add_column("investigation_note", sa.Column("facts", JSONB, nullable=False))
    op.add_column("investigation_note", sa.Column("reasons", JSONB, nullable=False))
    op.add_column("investigation_note", sa.Column("summary", sa.String(300)))
    op.alter_column("investigation_note", "prompt_version", nullable=True)
    op.drop_column("investigation_note", "text")


def downgrade() -> None:
    op.execute("DELETE FROM investigation_note")
    op.add_column("investigation_note", sa.Column("text", sa.String(), nullable=False))
    op.alter_column("investigation_note", "prompt_version", nullable=False)
    op.drop_column("investigation_note", "summary")
    op.drop_column("investigation_note", "reasons")
    op.drop_column("investigation_note", "facts")
