"""Add vectors to documents processed before the search model was installed."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import build_engine
from app.embeddings import embed_document, installed
from app.models import Document, PageVector


def main():
    if not installed():
        raise SystemExit("Run python scripts/setup_search.py first.")
    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env", interpolate=False)
    engine = build_engine(os.environ["DATABASE_URL"])
    try:
        with Session(engine) as db:
            ids = db.scalars(select(Document.id).where(
                Document.text_status == "ready",
                Document.id.not_in(select(PageVector.document_id)),
            )).all()
        for document_id in ids:
            done = embed_document(engine, document_id)
            print(f"{'Indexed' if done else 'Skipped'} document {document_id}")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
