"""Search inside the extracted pages of the signed-in student's documents."""

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import and_, func, literal_column, select

from app.auth import DB, Account
from app.courses import owned_course
from app.models import Course, Document, DocumentPage
from app.text_search import excerpt, words

router = APIRouter(tags=["Search"])
MAX_TERMS = 10


class ExcerptPart(BaseModel):
    text: str
    match: bool


class SearchHit(BaseModel):
    document_id: int
    title: str
    course_id: int
    page_count: int
    page_number: int
    is_ocr: bool
    excerpt: list[ExcerptPart]


def contains_all(terms: list[str], dialect: str):
    """Match pages where every term begins a word."""
    # Turkish adds suffixes, so "normalizasyon" must also find "normalizasyonun".
    # Terms hold only letters and digits, leaving no tsquery or LIKE operators.
    if dialect == "postgresql":
        # The expression must equal the one in ix_document_pages_search.
        vector = literal_column("to_tsvector('simple', document_pages.search_text)")
        query = " & ".join(f"{term}:*" for term in terms)
        return vector.op("@@")(func.to_tsquery(literal_column("'simple'"), query))
    return and_(*(DocumentPage.search_text.like(f"% {term}%") for term in terms))


@router.get(
    "/search",
    response_model=list[SearchHit],
    responses={200: {"headers": {"X-Total-Count": {"schema": {"type": "integer"}}}}},
)
def search_pages(
    user: Account,
    db: DB,
    response: Response,
    q: str = Query(max_length=250),
    course_id: int | None = Query(None, gt=0, le=2147483647),
    min_pages: int | None = Query(None, ge=1, le=2147483647),
    page: int = Query(1, ge=1, le=2147483647),
    page_size: int = Query(10, ge=1, le=50),
):
    """Return pages containing every word of the query, newest document first."""
    terms = list(dict.fromkeys(words(q)))[:MAX_TERMS]
    if not any(len(term) >= 2 for term in terms):
        raise HTTPException(422, "Search term is too short")
    stmt = (
        select(DocumentPage, Document)
        .join(Document, Document.id == DocumentPage.document_id)
        .join(Course, Course.id == Document.course_id)
        .where(Course.user_id == user.id, contains_all(terms, db.get_bind().dialect.name))
    )
    if course_id is not None:
        owned_course(course_id, user, db)
        stmt = stmt.where(Document.course_id == course_id)
    if min_pages is not None:
        stmt = stmt.where(Document.page_count >= min_pages)

    count = db.scalar(stmt.with_only_columns(func.count()))
    response.headers["X-Total-Count"] = str(count)
    response.headers["Cache-Control"] = "private, no-store"
    rows = db.execute(
        stmt.order_by(Document.id.desc(), DocumentPage.page_number)
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    return [
        SearchHit(
            document_id=doc.id,
            title=doc.title,
            course_id=doc.course_id,
            page_count=doc.page_count,
            page_number=hit.page_number,
            is_ocr=hit.is_ocr,
            excerpt=excerpt(hit.content, terms),
        )
        for hit, doc in rows
    ]
