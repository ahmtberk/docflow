"""Flag pages where text was recognized from an image."""

from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"


def upgrade():
    op.add_column("document_pages", sa.Column(
        "is_ocr", sa.Boolean, nullable=False, server_default=sa.false()
    ))


def downgrade():
    op.drop_column("document_pages", "is_ocr")
