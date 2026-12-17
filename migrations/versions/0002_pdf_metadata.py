"""Store the PDF size and page count without changing existing rows."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.add_column("documents", sa.Column("size_bytes", sa.Integer, nullable=True))
    op.add_column("documents", sa.Column("page_count", sa.Integer, nullable=True))


def downgrade():
    op.drop_column("documents", "page_count")
    op.drop_column("documents", "size_bytes")
