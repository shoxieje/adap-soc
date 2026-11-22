"""Add onboarding_session, review_case, decision, investigation_note and alert provenance columns

Revision ID: a1b2c3d4e501
Revises: 9a4c3d5e6f74
Create Date: 2026-11-22 22:05:00.000000

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "a1b2c3d4e501"
down_revision = "9a4c3d5e6f74"
branch_labels = None
depends_on = None


def _str(n: int) -> sqlmodel.sql.sqltypes.AutoString:
    return sqlmodel.sql.sqltypes.AutoString(length=n)


def upgrade():
    op.add_column("alert", sa.Column("model_version", _str(64), nullable=True))
    op.add_column("alert", sa.Column("model_sha256", _str(64), nullable=True))
    op.add_column("alert", sa.Column("trace_id", _str(32), nullable=True))

    op.create_table(
        "onboarding_session",
        sa.Column("case_id", _str(64), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("status", _str(24), nullable=False),
        sa.Column("card_retakes", sa.Integer(), nullable=False),
        sa.Column("front_capture_id", _str(32), nullable=True),
        sa.Column("back_capture_id", _str(32), nullable=True),
        sa.Column("liveness_capture_id", _str(32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["front_capture_id"], ["capture.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["back_capture_id"], ["capture.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["liveness_capture_id"], ["capture.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("case_id"),
    )
    op.create_index(
        "ix_onboarding_session_owner_id",
        "onboarding_session",
        ["owner_id"],
        unique=False,
    )

    op.create_table(
        "review_case",
        sa.Column("case_id", _str(64), nullable=False),
        sa.Column("kind", _str(24), nullable=False),
        sa.Column("status", _str(16), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("applicant_id", _str(64), nullable=True),
        sa.Column("run_id", _str(64), nullable=True),
        sa.Column("alert_id", _str(64), nullable=True),
        sa.Column("assigned_to", _str(64), nullable=True),
        sa.Column("decision_id", _str(64), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(kind = 'onboarding' AND applicant_id IS NOT NULL AND run_id IS NULL AND alert_id IS NULL) "
            "OR (kind = 'transaction_alert' AND applicant_id IS NULL AND run_id IS NOT NULL AND alert_id IS NOT NULL)",
            name="ck_review_case_kind_target",
        ),
        sa.ForeignKeyConstraint(
            ["run_id", "alert_id"],
            ["alert.run_id", "alert.alert_id"],
            name="fk_review_case_alert",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("case_id"),
    )
    op.create_index("ix_review_case_kind", "review_case", ["kind"], unique=False)
    op.create_index("ix_review_case_status", "review_case", ["status"], unique=False)
    op.create_index(
        "ix_review_case_applicant_id", "review_case", ["applicant_id"], unique=False
    )
    op.create_index(
        "ix_review_case_assigned_to", "review_case", ["assigned_to"], unique=False
    )
    op.create_index(
        "ix_review_case_one_per_alert",
        "review_case",
        ["run_id", "alert_id"],
        unique=True,
        postgresql_where=sa.text("alert_id IS NOT NULL"),
    )

    op.create_table(
        "decision",
        sa.Column("decision_id", _str(64), nullable=False),
        sa.Column("case_id", _str(64), nullable=False),
        sa.Column("outcome", _str(8), nullable=False),
        sa.Column("decided_by", _str(16), nullable=False),
        sa.Column("rule_trace", postgresql.JSONB(), nullable=False),
        sa.Column("flags", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("policy_version", _str(64), nullable=False),
        sa.Column("reviewer_id", _str(64), nullable=True),
        sa.Column("reason_code", _str(64), nullable=True),
        sa.Column("action", _str(32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("decision_id"),
    )
    op.create_index("ix_decision_case_id", "decision", ["case_id"], unique=False)

    op.create_table(
        "investigation_note",
        sa.Column("note_id", _str(64), nullable=False),
        sa.Column("run_id", _str(64), nullable=False),
        sa.Column("alert_id", _str(64), nullable=False),
        sa.Column("text", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("tool_call_ids", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("prompt_version", _str(64), nullable=False),
        sa.Column("provenance_checked", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id", "alert_id"],
            ["alert.run_id", "alert.alert_id"],
            name="fk_investigation_note_alert",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("note_id"),
    )
    op.create_index(
        "ix_investigation_note_alert",
        "investigation_note",
        ["run_id", "alert_id"],
        unique=False,
    )


def downgrade():
    op.drop_index("ix_investigation_note_alert", table_name="investigation_note")
    op.drop_table("investigation_note")
    op.drop_index("ix_decision_case_id", table_name="decision")
    op.drop_table("decision")
    op.drop_index("ix_review_case_one_per_alert", table_name="review_case")
    op.drop_index("ix_review_case_assigned_to", table_name="review_case")
    op.drop_index("ix_review_case_applicant_id", table_name="review_case")
    op.drop_index("ix_review_case_status", table_name="review_case")
    op.drop_index("ix_review_case_kind", table_name="review_case")
    op.drop_table("review_case")
    op.drop_index("ix_onboarding_session_owner_id", table_name="onboarding_session")
    op.drop_table("onboarding_session")
    op.drop_column("alert", "trace_id")
    op.drop_column("alert", "model_sha256")
    op.drop_column("alert", "model_version")
