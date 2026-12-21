"""Store one vector per part of a page for search by meaning."""

from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"


def upgrade():
    op.create_table(
        "page_vectors",
        sa.Column("document_id", sa.Integer, primary_key=True),
        sa.Column("page_number", sa.Integer, primary_key=True),
        sa.Column("chunk", sa.Integer, primary_key=True),
        sa.Column("vector", sa.LargeBinary, nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id", "page_number"],
            ["document_pages.document_id", "document_pages.page_number"],
            ondelete="CASCADE",
        ),
    )


def downgrade():
    op.drop_table("page_vectors")
