import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import (
    APIRouter, BackgroundTasks, HTTPException, Query, Request, Response, UploadFile,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.auth import DB, Account
from app.courses import ID, owned_course
from app.models import Course, Document, DocumentPage
from app.pdf_validation import InvalidPDF, UploadTooLarge, inspect_upload
from app.processing import dispatch, new_job, queue_existing
from app.storage import file_path

router = APIRouter(tags=["Documents"])
MAX_BYTES = 20 * 1024 * 1024
logger = logging.getLogger(__name__)


class DocumentResponse(BaseModel):
    id: int
    title: str
    course_id: int
    size_bytes: int | None
    page_count: int | None
    text_status: str
    queued_at: datetime | None
    created_at: datetime | None


class DocumentInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=1, max_length=250, pattern=r"^[^/\\\x00-\x1f\x7f]+$")


def owned_document(document_id: int, user: Account, db: DB) -> Document:
    doc = db.scalar(
        select(Document)
        .join(Course)
        .where(Document.id == document_id, Course.user_id == user.id)
    )
    if doc is None:
        raise HTTPException(404, "Document not found")
    return doc


@router.post(
    "/courses/{course_id}/documents", status_code=201, response_model=DocumentResponse
)
def upload_document(
    course_id: ID, file: UploadFile, request: Request, user: Account, db: DB,
    tasks: BackgroundTasks,
):
    owned_course(course_id, user, db)
    name = file.filename or ""
    try:
        size_bytes, page_count = inspect_upload(file.file, name, MAX_BYTES)
    except UploadTooLarge as err:
        raise HTTPException(413, str(err)) from err
    except InvalidPDF as err:
        raise HTTPException(400, str(err)) from err
    title = Path(name).stem.strip()
    if not title or len(title) > 250:
        raise HTTPException(400, "Invalid document title")
    doc = Document(
        course_id=course_id,
        title=title,
        size_bytes=size_bytes,
        page_count=page_count,
        filename=f"uploads/{course_id}/{uuid4().hex}.pdf",
        **new_job(),
    )
    path = file_path(request.app.state.uploads, doc)
    path.parent.mkdir(exist_ok=True)
    output = path.open("xb")
    try:
        with output:
            shutil.copyfileobj(file.file, output, length=1024 * 1024)
        db.add(doc)
        db.commit()
    except Exception as exc:
        db.rollback()
        path.unlink(missing_ok=True)
        if isinstance(exc, IntegrityError):
            raise HTTPException(409, "Course changed, refresh and try again") from exc
        raise
    tasks.add_task(
        dispatch, request.app.state.engine, request.app.state.uploads, doc.id, doc.text_job
    )
    return doc


@router.get(
    "/documents",
    response_model=list[DocumentResponse],
    responses={200: {"headers": {"X-Total-Count": {"schema": {"type": "integer"}}}}},
)
def list_documents(
    user: Account,
    db: DB,
    response: Response,
    course_id: int | None = Query(None, gt=0, le=2147483647),
    q: str = Query("", max_length=250, pattern=r"^[^\x00]*$"),
    min_pages: int | None = Query(None, ge=1, le=2147483647),
    sort: Literal["newest", "oldest", "pages", "size"] = "newest",
    page: int = Query(1, ge=1, le=2147483647),
    page_size: int = Query(20, ge=1, le=100),
):
    """Return one page and the total number of matches before pagination."""
    stmt = select(Document).join(Course).where(Course.user_id == user.id)
    if course_id is not None:
        owned_course(course_id, user, db)
        stmt = stmt.where(Document.course_id == course_id)
    if min_pages is not None:
        stmt = stmt.where(Document.page_count >= min_pages)
    if q.strip():
        upper, lower = "IİÇĞÖŞÜ", "ıiçğöşü"
        title = func.lower(func.translate(Document.title, upper, lower))
        term = q.strip().translate(str.maketrans(upper, lower)).lower()
        stmt = stmt.where(title.contains(term, autoescape=True))

    count = db.scalar(stmt.with_only_columns(func.count(Document.id)))
    response.headers["X-Total-Count"] = str(count)
    # The unique ID breaks ties so equal page counts never shuffle between pages.
    ordering = {
        "newest": (Document.id.desc(),),
        "oldest": (Document.id.asc(),),
        "pages": (Document.page_count.desc().nulls_last(), Document.id.desc()),
        "size": (Document.size_bytes.desc().nulls_last(), Document.id.desc()),
    }
    stmt = stmt.order_by(*ordering[sort]).limit(page_size).offset((page - 1) * page_size)
    return db.scalars(stmt).all()


@router.post("/documents/{document_id}/process", status_code=202)
def retry_extraction(
    document_id: ID, request: Request, user: Account, db: DB, tasks: BackgroundTasks
):
    owned_document(document_id, user, db)
    job = queue_existing(db, document_id)
    if not job:
        raise HTTPException(409, "Document already processed or in progress")
    tasks.add_task(
        dispatch, request.app.state.engine, request.app.state.uploads, document_id, job
    )
    return {"text_status": "queued"}


class PageResponse(BaseModel):
    page_number: int
    content: str
    is_ocr: bool


@router.get("/documents/{document_id}/pages/{page_number}", response_model=PageResponse)
def read_page(document_id: ID, page_number: ID, user: Account, db: DB, response: Response):
    owned_document(document_id, user, db)
    page = db.get(DocumentPage, (document_id, page_number))
    if page is None:
        raise HTTPException(404, "Page not found")
    response.headers["Cache-Control"] = "private, no-store"
    return page


@router.get("/documents/{document_id}/download", response_class=FileResponse)
def download_document(document_id: ID, request: Request, user: Account, db: DB):
    doc = owned_document(document_id, user, db)
    path = file_path(request.app.state.uploads, doc)
    if not path.is_file():
        raise HTTPException(404, "File not found")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"{doc.title}.pdf",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.patch("/documents/{document_id}", response_model=DocumentResponse)
def rename_document(document_id: ID, data: DocumentInput, user: Account, db: DB):
    doc = owned_document(document_id, user, db)
    doc.title = data.title
    db.commit()
    return doc


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: ID, request: Request, user: Account, db: DB):
    doc = owned_document(document_id, user, db)
    path = file_path(request.app.state.uploads, doc)
    db.delete(doc)
    db.commit()
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.exception("Failed to remove unreferenced file %s", path)
