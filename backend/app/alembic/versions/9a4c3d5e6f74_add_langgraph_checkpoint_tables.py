"""Add the LangGraph checkpoint tables: the onboarding graph's case memory

Revision ID: 9a4c3d5e6f74
Revises: 8f3b2c4d5e63
Create Date: 2026-11-22 16:00:00.000000

The tables are the ones `langgraph-checkpoint-postgres` (pinned by uv.lock) creates with
`PostgresSaver.setup()`, which keeps its own version in `checkpoint_migrations`. Its indexes
are built CONCURRENTLY, so it runs outside the migration's transaction.
"""
from typing import Any, cast

from alembic import op
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection

# revision identifiers, used by Alembic.
revision = "9a4c3d5e6f74"
down_revision = "8f3b2c4d5e63"
branch_labels = None
depends_on = None


def upgrade():
    with op.get_context().autocommit_block():
        conn = cast(Connection[Any], op.get_bind().connection.driver_connection)
        PostgresSaver(conn).setup()


def downgrade():
    op.execute(
        "DROP TABLE IF EXISTS checkpoint_writes, checkpoint_blobs, checkpoints, "
        "checkpoint_migrations"
    )
