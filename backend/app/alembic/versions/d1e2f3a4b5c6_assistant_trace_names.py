"""Name the reviewer assistant's stored traces as the code names them: `assistant.*`.

Traces and spans are observability rows the AI log reads by name. The audit log is
hash-chained history and is left as written.
"""

from alembic import op

revision = "d1e2f3a4b5c6"
down_revision = "c6e71a40f9d2"
branch_labels = None
depends_on = None


def _rename(old: str, new: str) -> None:
    for table in ("trace", "trace_span"):
        op.execute(
            f"UPDATE {table} SET name = '{new}.' || substr(name, {len(old) + 2}) "
            f"WHERE name LIKE '{old}.%'"
        )
    op.execute(
        f"UPDATE trace_span SET attrs = replace(attrs::text, '{old}_', '{new}_')::jsonb "
        f"WHERE attrs::text LIKE '%{old}\\_%'"
    )


def upgrade() -> None:
    _rename("copilot", "assistant")


def downgrade() -> None:
    _rename("assistant", "copilot")
