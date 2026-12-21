from datetime import datetime

from sqlalchemy import (
    DateTime, ForeignKey, ForeignKeyConstraint, Index, LargeBinary, String, Text, false,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, nullable=True
    )


class Course(Base):
    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)

    title: Mapped[str] = mapped_column(String(255), nullable=False)

    filename: Mapped[str] = mapped_column(String(255), nullable=False)

    # Older uploads may have no readable file to extract these values from.
    size_bytes: Mapped[int | None]
    page_count: Mapped[int | None]
    text_status: Mapped[str] = mapped_column(String(16), server_default="pending")
    text_job: Mapped[str | None] = mapped_column(String(32))
    queued_at: Mapped[datetime | None]

    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), index=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class DocumentPage(Base):
    __tablename__ = "document_pages"

    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    page_number: Mapped[int] = mapped_column(primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    is_ocr: Mapped[bool] = mapped_column(server_default=false())
    # Lowercase words without accents. See app.text_search.
    search_text: Mapped[str] = mapped_column(Text, server_default="")


# SQLite has no tsvector and scans the pages instead.
Index(
    "ix_document_pages_search",
    text("to_tsvector('simple', search_text)"),
    postgresql_using="gin",
    _table=DocumentPage.__table__,
).ddl_if(dialect="postgresql")


class PageVector(Base):
    __tablename__ = "page_vectors"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "page_number"],
            ["document_pages.document_id", "document_pages.page_number"],
            ondelete="CASCADE",
        ),
    )

    document_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    page_number: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    chunk: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    # 384 little-endian float32 numbers. See app.embeddings.
    vector: Mapped[bytes] = mapped_column(LargeBinary)
