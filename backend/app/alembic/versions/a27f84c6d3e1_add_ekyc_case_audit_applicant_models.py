"""Add onboarding case, audit event, and applicant profile tables.

Revision ID: a27f84c6d3e1
Revises: 4f8a2c6d1e07
Create Date: 2026-11-18 00:00:00.000000

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

# revision identifiers, used by Alembic.
revision = "a27f84c6d3e1"
down_revision = "4f8a2c6d1e07"
branch_labels = None
depends_on = None

casekind = sa.Enum("onboarding", "transaction_alert", name="casekind")
casestatus = sa.Enum("open", "in_review", "decided", name="casestatus")


def upgrade():
    op.create_table(
        "ekyc_applicant_profile",
        sa.Column("applicant_id", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("id_number_hash", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True),
        sa.Column("face_embedding_ref", sqlmodel.sql.sqltypes.AutoString(length=256), nullable=True),
        sa.Column("sessions", sa.JSON(), nullable=False),
        sa.Column("attempts", sa.JSON(), nullable=False),
        sa.Column("decision_ids", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("applicant_id"),
    )
    op.create_index(
        op.f("ix_ekyc_applicant_profile_user_id"),
        "ekyc_applicant_profile",
        ["user_id"],
        unique=False,
    )
    op.create_table(
        "ekyc_audit_event",
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor", sqlmodel.sql.sqltypes.AutoString(length=128), nullable=False),
        sa.Column("type", sqlmodel.sql.sqltypes.AutoString(length=128), nullable=False),
        sa.Column("payload_ref", sqlmodel.sql.sqltypes.AutoString(length=256), nullable=False),
        sa.Column("prev_hash", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("hash", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.PrimaryKeyConstraint("seq"),
    )
    op.create_index(
        op.f("ix_ekyc_audit_event_hash"),
        "ekyc_audit_event",
        ["hash"],
        unique=True,
    )
    op.create_table(
        "ekyc_case",
        sa.Column("case_id", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
        sa.Column("kind", casekind, nullable=False),
        sa.Column("status", casestatus, nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("applicant_id", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True),
        sa.Column("alert_id", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True),
        sa.Column("assigned_to", sa.Uuid(), nullable=True),
        sa.Column("decision_id", sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True),
        sa.ForeignKeyConstraint(
            ["applicant_id"], ["ekyc_applicant_profile.applicant_id"]
        ),
        sa.ForeignKeyConstraint(["assigned_to"], ["user.id"]),
        sa.PrimaryKeyConstraint("case_id"),
    )
    op.create_index(
        op.f("ix_ekyc_case_applicant_id"),
        "ekyc_case",
        ["applicant_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(op.f("ix_ekyc_case_applicant_id"), table_name="ekyc_case")
    op.drop_table("ekyc_case")
    op.drop_index(op.f("ix_ekyc_audit_event_hash"), table_name="ekyc_audit_event")
    op.drop_table("ekyc_audit_event")
    op.drop_index(
        op.f("ix_ekyc_applicant_profile_user_id"),
        table_name="ekyc_applicant_profile",
    )
    op.drop_table("ekyc_applicant_profile")
    casestatus.drop(op.get_bind())
    casekind.drop(op.get_bind())
