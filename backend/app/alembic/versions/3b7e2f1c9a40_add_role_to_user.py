"""Add role to user: applicant or reviewer (D-037)

Revision ID: 3b7e2f1c9a40
Revises: fe56fa70289e
Create Date: 2026-11-13 12:00:00.000000

"""
import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "3b7e2f1c9a40"
down_revision = "fe56fa70289e"
branch_labels = None
depends_on = None

role = sa.Enum("applicant", "reviewer", name="role")


def upgrade():
    role.create(op.get_bind())
    op.add_column(
        "user",
        sa.Column("role", role, nullable=False, server_default="applicant"),
    )
    # Superusers are admins, and an admin is a reviewer.
    op.execute("UPDATE \"user\" SET role = 'reviewer' WHERE is_superuser")


def downgrade():
    op.drop_column("user", "role")
    role.drop(op.get_bind())
