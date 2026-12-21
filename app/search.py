"""Search inside the extracted pages of the signed-in student's documents."""

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import and_, func, literal_column, or_, select

from app.auth import DB, Account
from app.courses import owned_course
from app.embeddings import chunks, installed, nearest
from app.models import Course, Document, DocumentPage, PageVector
from app.text_search import excerpt, variants, words

router = APIRouter(tags=["Search"])
MAX_TERMS = 10
PREVIEW_CHARS = 260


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
    """Match pages where every term, or its other number, begins a word."""
    # Turkish adds suffixes, so "normalizasyon" must also find "normalizasyonun".
    # Terms hold only letters and digits, leaving no tsquery or LIKE operators.
    if dialect == "postgresql":
        # The expression must equal the one in ix_document_pages_search.
        vector = literal_column("to_tsvector('simple', document_pages.search_text)")
        query = " & ".join(
            "(" + " | ".join(f"{form}:*" for form in variants(term)) + ")"
            for term in terms
        )
        return vector.op("@@")(func.to_tsquery(literal_column("'simple'"), query))
    return and_(*(
        or_(*(DocumentPage.search_text.like(f"% {form}%") for form in variants(term)))
        for term in terms
    ))


def query_terms(q: str) -> list[str]:
    terms = list(dict.fromkeys(words(q)))[:MAX_TERMS]
    if not any(len(term) >= 2 for term in terms):
        raise HTTPException(422, "Search term is too short")
    return terms


def owned_only(stmt, user: Account, db: DB, course_id: int | None, min_pages: int | None):
    """Limit a statement that joins documents to the user's own courses."""
    stmt = stmt.join(Course, Course.id == Document.course_id).where(
        Course.user_id == user.id
    )
    if course_id is not None:
        owned_course(course_id, user, db)
        stmt = stmt.where(Document.course_id == course_id)
    if min_pages is not None:
        stmt = stmt.where(Document.page_count >= min_pages)
    return stmt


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
    terms = query_terms(q)
    stmt = owned_only(
        select(DocumentPage, Document)
        .join(Document, Document.id == DocumentPage.document_id)
        .where(contains_all(terms, db.get_bind().dialect.name)),
        user, db, course_id, min_pages,
    )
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
            excerpt=excerpt(hit.content, [f for t in terms for f in variants(t)]),
        )
        for hit, doc in rows
    ]


@router.get("/search/similar", response_model=list[SearchHit])
def similar_pages(
    user: Account,
    db: DB,
    response: Response,
    q: str = Query(max_length=250),
    course_id: int | None = Query(None, gt=0, le=2147483647),
    min_pages: int | None = Query(None, ge=1, le=2147483647),
    limit: int = Query(5, ge=1, le=20),
):
    """Return the pages closest in meaning, also across Turkish and English.

    There is always a closest page, so the first result is not proof of a match.
    """
    query_terms(q)
    stmt = owned_only(
        select(
            PageVector.document_id, PageVector.page_number,
            PageVector.chunk, PageVector.vector,
        ).join(Document, Document.id == PageVector.document_id),
        user, db, course_id, min_pages,
    )
    if not installed():
        raise HTTPException(503, "Search model is not installed")
    response.headers["Cache-Control"] = "private, no-store"
    results = []
    for document_id, number, chunk in nearest(db.execute(stmt).all(), q, limit):
        hit = db.get(DocumentPage, (document_id, number))
        doc = db.get(Document, document_id)
        if hit is None or doc is None:
            continue
        # The vector belongs to one part of the page. Show where that part begins.
        text = chunks(hit.content)[chunk]
        preview = text
        if len(text) > PREVIEW_CHARS:
            preview = text[:PREVIEW_CHARS].rsplit(" ", 1)[0] + " …"
        results.append(SearchHit(
            document_id=doc.id,
            title=doc.title,
            course_id=doc.course_id,
            page_count=doc.page_count,
            page_number=number,
            is_ocr=hit.is_ocr,
            excerpt=[{"text": preview, "match": False}],
        ))
    return results
