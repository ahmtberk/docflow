import logging
import re
import shutil
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth import DB, Account
from app.courses import ID, owned_course
from app.models import Course, Document
from app.pdf_validation import InvalidPDF, UploadTooLarge, inspect_upload

router = APIRouter(tags=["Documents"])
MAX_BYTES = 20 * 1024 * 1024
logger = logging.getLogger(__name__)


class DocumentResponse(BaseModel):
    id: int
    title: str
    course_id: int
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


def file_path(root: Path, doc: Document) -> Path:
    # Existing records use uploads\<course_id>\<uuid>.pdf on Windows.
    name = doc.filename.replace("\\", "/")
    prefix = f"uploads/{doc.course_id}/"
    if not name.startswith(prefix) or not re.fullmatch(
        r"[a-f0-9]{32}\.pdf", name[len(prefix) :]
    ):
        raise HTTPException(404, "File not found")
    path = root / str(doc.course_id) / name[len(prefix) :]
    if path.resolve() != path:
        raise HTTPException(404, "File not found")
    return path


@router.post(
    "/courses/{course_id}/documents", status_code=201, response_model=DocumentResponse
)
def upload_document(
    course_id: ID, file: UploadFile, request: Request, user: Account, db: DB
):
    owned_course(course_id, user, db)
    name = file.filename or ""
    try:
        inspect_upload(file.file, name, MAX_BYTES)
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
        filename=f"uploads/{course_id}/{uuid4().hex}.pdf",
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
    return doc


@router.get("/documents", response_model=list[DocumentResponse])
def list_documents(
    user: Account, db: DB, course_id: int | None = Query(None, gt=0, le=2147483647)
):
    stmt = select(Document).join(Course).where(Course.user_id == user.id)
    if course_id is not None:
        owned_course(course_id, user, db)
        stmt = stmt.where(Document.course_id == course_id)
    return db.scalars(stmt.order_by(Document.id.desc())).all()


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
