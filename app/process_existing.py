"""Process pre-existing PDFs once, skipping completed or active jobs."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import build_engine
from app.models import Document
from app.processing import dispatch, queue_existing


def main():
    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env", interpolate=False)
    uploads = (root / os.getenv("UPLOAD_DIR", "uploads")).resolve()
    engine = build_engine(os.environ["DATABASE_URL"])
    try:
        with Session(engine) as db:
            ids = db.scalars(
                select(Document.id).where(Document.text_status != "ready")
            ).all()
            for document_id in ids:
                job = queue_existing(db, document_id)
                if job:
                    dispatch(engine, uploads, document_id, job)
                    print(f"Submitted document {document_id}")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
