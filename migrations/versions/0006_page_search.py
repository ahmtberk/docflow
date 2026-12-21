"""Store normalized page text and index its words on PostgreSQL."""

import re
import unicodedata

from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"


def search_text(content):
    # A frozen copy of app.text_search, so later changes there cannot alter this step.
    folded = "".join(
        "i" if part == "ı" else part
        for char in content[:100_000]
        for part in unicodedata.normalize("NFKD", char).casefold()
        if unicodedata.category(part) != "Mn"
    )
    return " " + " ".join(re.findall(r"[^\W_]+", folded))


def upgrade():
    op.add_column("document_pages", sa.Column(
        "search_text", sa.Text, nullable=False, server_default=""
    ))
    pages = sa.table(
        "document_pages",
        sa.column("document_id", sa.Integer),
        sa.column("page_number", sa.Integer),
        sa.column("content", sa.Text),
        sa.column("search_text", sa.Text),
    )
    connection = op.get_bind()
    # One document at a time keeps memory use bounded.
    documents = connection.scalars(sa.select(pages.c.document_id).distinct()).all()
    for document_id in documents:
        rows = connection.execute(
            sa.select(pages.c.page_number, pages.c.content)
            .where(pages.c.document_id == document_id)
        ).all()
        connection.execute(
            sa.update(pages).where(
                pages.c.document_id == document_id,
                pages.c.page_number == sa.bindparam("number"),
            ).values(search_text=sa.bindparam("normalized")),
            [{"number": n, "normalized": search_text(text)} for n, text in rows],
        )
    if connection.dialect.name == "postgresql":
        op.create_index(
            "ix_document_pages_search", "document_pages",
            [sa.text("to_tsvector('simple', search_text)")],
            postgresql_using="gin",
        )


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.drop_index("ix_document_pages_search", table_name="document_pages")
    op.drop_column("document_pages", "search_text")
