"""merge migration heads

Revision ID: 303e1dc1625c
Revises: a27f84c6d3e1
Create Date: 2026-11-19 09:37:47.274668

"""
from alembic import op
import sqlalchemy as sa
import sqlmodel.sql.sqltypes


# revision identifiers, used by Alembic.
revision = '303e1dc1625c'
down_revision = 'a27f84c6d3e1'
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
