"""A decision carries the trace id of the run that made it

Revision ID: e5f6a7b8c905
Revises: d4e5f6a7b804
Create Date: 2026-11-23 11:00:00.000000

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

# revision identifiers, used by Alembic.
revision = "e5f6a7b8c905"
down_revision = "d4e5f6a7b804"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "decision",
        sa.Column(
            "trace_id", sqlmodel.sql.sqltypes.AutoString(length=32), nullable=True
        ),
    )
    op.create_index("ix_decision_trace_id", "decision", ["trace_id"])


def downgrade():
    op.drop_index("ix_decision_trace_id", table_name="decision")
    op.drop_column("decision", "trace_id")
