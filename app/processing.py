"""The API's local background task and the Celery worker use the same extractor."""

import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from pypdf import PdfReader
from sqlalchemy import Engine, insert, update
from sqlalchemy.orm import Session

from app.embeddings import embed_document
from app.models import Document, DocumentPage
from app.ocr import read_scans
from app.storage import file_path
from app.text_search import search_text

logger = logging.getLogger(__name__)
STALE_AFTER = timedelta(minutes=10)
MAX_CHARACTERS = 5_000_000
MAX_PAGES = 2500


def utc_now():
    return datetime.now(UTC).replace(tzinfo=None)


def new_job():
    return {"text_status": "queued", "text_job": uuid4().hex, "queued_at": utc_now()}


def queue_existing(db: Session, document_id: int) -> str | None:
    # Recover abandoned jobs without letting two requests start the same job.
    job = new_job()
    result = db.execute(
        update(Document)
        .where(
            Document.id == document_id,
            Document.text_status.in_(["pending", "failed", "no_text"])
            | (
                Document.text_status.in_(["queued", "processing"])
                & (Document.queued_at < utc_now() - STALE_AFTER)
            ),
        )
        .values(**job)
    )
    db.commit()
    return job["text_job"] if result.rowcount else None


def extract_pages(path: Path) -> list[tuple[str, bool]]:
    pages = []
    scans = []
    total = 0
    with path.open("rb") as stream:
        reader = PdfReader(stream)
        if not 1 <= len(reader.pages) <= MAX_PAGES:
            raise ValueError("PDF page limit exceeded")
        for page in reader.pages:
            # Keep blank pages so stored page numbers match the original PDF.
            text = (page.extract_text() or "").replace("\x00", "").strip()
            total += len(text)
            if total > MAX_CHARACTERS:
                raise ValueError("PDF text limit exceeded")
            if not text and len(page.images):
                scans.append(len(pages))
            pages.append((text, False))
    if scans:
        for index, text in read_scans(path, scans):
            total += len(text)
            if total > MAX_CHARACTERS:
                raise ValueError("PDF text limit exceeded")
            pages[index] = (text, True)
    return pages


def job_update(document_id: int, job: str, status: str):
    return update(Document).where(
        Document.id == document_id,
        Document.text_job == job,
        Document.text_status == status,
    )


def mark_failed(engine, document_id, job, status):
    with engine.begin() as conn:
        conn.execute(job_update(document_id, job, status).values(text_status="failed"))


def process_document(engine: Engine, uploads: Path, document_id: int, job: str):
    with Session(engine) as db, db.begin():
        claimed = db.execute(
            job_update(document_id, job, "queued").values(text_status="processing")
        )
        if not claimed.rowcount:
            return
        doc = db.get(Document, document_id)
        db.expunge(doc)

    try:
        # Release the database connection while pypdf does the expensive work.
        pages = extract_pages(file_path(uploads, doc))
        status = "ready" if any(text for text, _ in pages) else "no_text"
        with engine.begin() as conn:
            # Publish all pages atomically, only if the job still owns this row.
            saved = conn.execute(
                job_update(document_id, job, "processing").values(
                    text_status=status, page_count=len(pages)
                )
            )
            if saved.rowcount and status == "ready":
                conn.execute(
                    insert(DocumentPage),
                    [
                        {
                            "document_id": document_id,
                            "page_number": n,
                            "content": text,
                            "is_ocr": is_ocr,
                            "search_text": search_text(text),
                        }
                        for n, (text, is_ocr) in enumerate(pages, 1)
                    ],
                )
    except Exception as exc:
        # Database exceptions may contain document text. Log only the error type.
        logger.error("Extraction failed for %s (%s)", document_id, type(exc).__name__)
        mark_failed(engine, document_id, job, "processing")
        return
    # The text is already readable, so this slower step can finish later.
    if saved.rowcount and status == "ready":
        embed_document(engine, document_id)


def dispatch(engine: Engine, uploads: Path, document_id: int, job: str):
    if not os.getenv("REDIS_URL"):
        process_document(engine, uploads, document_id, job)
        return
    try:
        from app.worker import extract_pdf

        extract_pdf.apply_async(args=[document_id, job], retry=False)
    except Exception as exc:
        logger.error("Could not enqueue %s (%s)", document_id, type(exc).__name__)
        mark_failed(engine, document_id, job, "queued")
