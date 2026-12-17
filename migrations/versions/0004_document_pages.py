"""Keep extraction state on documents and store text by PDF page."""

from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"


def upgrade():
    op.add_column("documents", sa.Column(
        "text_status", sa.String(16), nullable=False, server_default="pending"
    ))
    op.add_column("documents", sa.Column("text_job", sa.String(32)))
    op.add_column("documents", sa.Column("queued_at", sa.DateTime))
    op.create_table(
        "document_pages",
        sa.Column("document_id", sa.Integer,
                  sa.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("page_number", sa.Integer, primary_key=True),
        sa.Column("content", sa.Text, nullable=False),
    )


def downgrade():
    op.drop_table("document_pages")
    op.drop_column("documents", "queued_at")
    op.drop_column("documents", "text_job")
    op.drop_column("documents", "text_status")
