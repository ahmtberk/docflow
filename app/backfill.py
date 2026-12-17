"""Fill in missing PDF metadata for documents uploaded before migration 0002."""

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database import build_engine
from app.documents import MAX_BYTES
from app.models import Document
from app.pdf_validation import InvalidPDF, inspect_upload
from app.storage import file_path


def fill_missing_metadata(db: Session, uploads: Path) -> tuple[int, int]:
    missing = or_(Document.size_bytes.is_(None), Document.page_count.is_(None))
    updated = skipped = 0
    for doc in db.scalars(select(Document).where(missing)):
        try:
            path = file_path(uploads, doc)
            with path.open("rb") as stream:
                doc.size_bytes, doc.page_count = inspect_upload(
                    stream, path.name, MAX_BYTES
                )
        except (HTTPException, OSError, InvalidPDF):
            print(f"Skipped document {doc.id} (missing or unreadable PDF)")
            skipped += 1
            continue
        updated += 1
    db.commit()
    return updated, skipped


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env", interpolate=False)
    uploads = (root / os.getenv("UPLOAD_DIR", "uploads")).resolve()
    engine = build_engine(os.environ["DATABASE_URL"])
    try:
        with Session(engine) as db:
            updated, skipped = fill_missing_metadata(db, uploads)
            print(f"Updated {updated}, skipped {skipped}")
    finally:
        engine.dispose()
