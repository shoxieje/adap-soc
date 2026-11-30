"""Legal texts the copilot cites: legal_document and legal_article (filled by init_db)."""

import sqlalchemy as sa
from alembic import op

revision = "c6d7e8f9a011"
down_revision = "b4c5d6e7f809"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "legal_document",
        sa.Column("doc_id", sa.String(32), primary_key=True),
        sa.Column("doc_number", sa.String(64), nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("issuer", sa.String(128), nullable=False),
        sa.Column("issued", sa.Date(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("status_note", sa.String(1024), nullable=True),
        sa.Column("amended_by", sa.String(256), nullable=True),
        sa.Column("replaced", sa.String(256), nullable=True),
        sa.Column("url", sa.String(1024), nullable=False),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "legal_article",
        sa.Column("ref", sa.String(64), primary_key=True),
        sa.Column(
            "doc_id",
            sa.String(32),
            sa.ForeignKey("legal_document.doc_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("article", sa.String(8), nullable=False),
        sa.Column("clause", sa.String(8), nullable=True),
        sa.Column("point", sa.String(4), nullable=True),
        sa.Column("heading", sa.String(512), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("version_label", sa.String(128), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
    )
    op.create_index("ix_legal_article_doc_id", "legal_article", ["doc_id"])


def downgrade() -> None:
    op.drop_index("ix_legal_article_doc_id", table_name="legal_article")
    op.drop_table("legal_article")
    op.drop_table("legal_document")
