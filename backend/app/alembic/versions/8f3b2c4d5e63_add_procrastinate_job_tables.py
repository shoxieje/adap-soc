"""Add the Procrastinate job tables: the job queue the api and the workers share

Revision ID: 8f3b2c4d5e63
Revises: 7e2a1b3c4d52
Create Date: 2026-11-22 15:00:00.000000

The schema is the one the installed Procrastinate ships (`procrastinate/sql/schema.sql`,
pinned by uv.lock). A Procrastinate upgrade that changes it comes with its own migration file.
"""
from importlib.resources import files

from alembic import op

# revision identifiers, used by Alembic.
revision = "8f3b2c4d5e63"
down_revision = "7e2a1b3c4d52"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(files("procrastinate.sql").joinpath("schema.sql").read_text())


def downgrade():
    op.execute(
        """
        DROP TABLE IF EXISTS procrastinate_periodic_defers, procrastinate_events,
            procrastinate_jobs, procrastinate_workers CASCADE;
        DO $$ DECLARE f regprocedure; BEGIN
            FOR f IN SELECT oid::regprocedure FROM pg_proc
                WHERE proname LIKE 'procrastinate\\_%' LOOP
                EXECUTE 'DROP FUNCTION ' || f || ' CASCADE';
            END LOOP;
        END $$;
        DROP TYPE IF EXISTS procrastinate_job_status, procrastinate_job_event_type,
            procrastinate_lock_mode, procrastinate_job_to_defer_v2 CASCADE;
        """
    )
