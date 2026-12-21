import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import build_engine, upgrade_database
from app.main import ROOT, app
from app.models import Document, DocumentPage
from app.text_search import excerpt, search_text, words
from tests.test_api import account, client, course, database_url  # noqa: F401
from tests.test_pdf import text_pdf


def add_document(course_id, title, *pages):
    with Session(app.state.engine) as db:
        doc = Document(
            course_id=course_id, title=title, filename="x.pdf",
            page_count=len(pages), text_status="ready",
        )
        db.add(doc)
        db.flush()
        for number, content in enumerate(pages, 1):
            db.add(DocumentPage(
                document_id=doc.id, page_number=number, content=content,
                search_text=search_text(content),
            ))
        db.commit()
        return doc.id


def find(client, headers, q, **params):
    response = client.get("/search", headers=headers, params={"q": q, **params})
    assert response.status_code == 200, response.text
    assert "no-store" in response.headers["cache-control"]
    pages = [(hit["document_id"], hit["page_number"]) for hit in response.json()]
    return int(response.headers["X-Total-Count"]), pages


def test_words_ignore_case_accents_and_ligatures():
    assert words("IŞIK ışık isik İSİK") == ["isik"] * 4
    assert words("ﬁnal_sınav, 3NF & x²") == ["final", "sinav", "3nf", "x2"]


def test_excerpt_marks_original_text():
    content = "başlangıç " * 30 + "İki aşamalı\n NORMALİZASYONUN amacı " + "son " * 100
    parts = excerpt(content, ["normalizasyon"])
    assert [p["text"] for p in parts if p["match"]] == ["NORMALİZASYON"]
    whole = "".join(p["text"] for p in parts)
    assert whole.startswith("… başlangıç") and whole.endswith("son …")
    assert "aşamalı NORMALİZASYONUN amacı" in whole
    # A ligature maps two folded characters back to one original character.
    assert excerpt("a ﬁnal", ["fi"])[1] == {"text": "ﬁ", "match": True}
    assert excerpt("denormalizasyon", ["normalizasyon"]) == []


def test_search_inside_pages(client):  # noqa: F811
    h = account(client)
    cid, other_course = course(client, h), course(client, h)
    a = add_document(
        cid, "Hafta 5", "Giriş", "Normalizasyonun amacı tekrarı azaltmaktır.",
        "Üçüncü normal form (3NF) ve ilişkisel IŞIK örneği",
    )
    b = add_document(other_course, "Hafta 6", "Denormalizasyon", "normalizasyon amacı")

    assert find(client, h, "NORMALİZASYON") == (2, [(b, 2), (a, 2)])
    assert find(client, h, "amaci normalizasyon", course_id=cid) == (1, [(a, 2)])
    assert find(client, h, "isik 3nf") == (1, [(a, 3)])
    # Every word must be on the same page.
    assert find(client, h, "giriş amacı") == (0, [])
    assert find(client, h, "normalizasyon", min_pages=3) == (1, [(a, 2)])
    assert find(client, h, "normalizasyon", page=2, page_size=1) == (2, [(a, 2)])
    assert find(client, h, "normalizasyon", page=3, page_size=1) == (2, [])
    hit = client.get("/search?q=3nf", headers=h).json()[0]
    assert hit["title"] == "Hafta 5" and hit["page_count"] == 3
    assert {"text": "3NF", "match": True} in hit["excerpt"]


def test_operators_are_plain_text(client):  # noqa: F811
    h = account(client)
    did = add_document(course(client, h), "Notes", "alpha beta")
    for q in ("alpha & !beta", "alpha:* | beta", "'alpha' <-> beta", "alpha% _beta"):
        assert find(client, h, q) == (1, [(did, 1)])
    for q in ("", " ", "%", "!&|", "a"):
        assert client.get("/search", headers=h, params={"q": q}).status_code == 422
    assert client.get("/search", headers=h).status_code == 422


def test_search_never_crosses_accounts(client):  # noqa: F811
    a, b = account(client), account(client, "other@example.com")
    cid = course(client, a)
    add_document(cid, "Private", "gizli konu")
    assert client.get("/search?q=gizli").status_code == 401
    assert find(client, a, "gizli")[0] == 1
    assert find(client, b, "gizli") == (0, [])
    assert client.get(f"/search?q=gizli&course_id={cid}", headers=b).status_code == 404


def test_uploaded_pdf_is_searchable_until_deleted(client):  # noqa: F811
    h = account(client)
    result = client.post(
        f"/courses/{course(client, h)}/documents", headers=h,
        files={"file": ("a.pdf", text_pdf())},
    )
    did = result.json()["id"]
    assert find(client, h, "last page") == (1, [(did, 3)])
    client.delete(f"/documents/{did}", headers=h)
    assert find(client, h, "last page") == (0, [])


def test_very_long_page(client):  # noqa: F811
    h = account(client)
    content = " ".join(f"kelime{n}" for n in range(200_000))
    did = add_document(course(client, h), "Long", content)
    assert find(client, h, "kelime9") == (1, [(did, 1)])


def test_migration_indexes_existing_pages(database_url):  # noqa: F811
    engine = build_engine(database_url)
    config = Config(ROOT / "alembic.ini")
    samples = ["IŞIK ﬁnal_x²", "", "Âlim — Öğrenci’nin 3NF notu"]
    try:
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0005")
            connection.execute(text(
                "INSERT INTO users (id, email, password_hash) VALUES (1, 'a@b.co', 'x')"))
            connection.execute(text(
                "INSERT INTO courses (id, name, user_id, created_at) "
                "VALUES (1, 'DB', 1, CURRENT_TIMESTAMP)"))
            connection.execute(text(
                "INSERT INTO documents (id, title, filename, course_id, created_at) "
                "VALUES (1, 'Notes', 'x.pdf', 1, CURRENT_TIMESTAMP)"))
            for number, content in enumerate(samples, 1):
                connection.execute(text(
                    "INSERT INTO document_pages (document_id, page_number, content) "
                    "VALUES (1, :n, :c)"), {"n": number, "c": content})
        upgrade_database(engine)
        with Session(engine) as db:
            for number, content in enumerate(samples, 1):
                assert db.get(DocumentPage, (1, number)).search_text == search_text(content)
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.downgrade(config, "0005")
            command.upgrade(config, "head")
    finally:
        engine.dispose()


def test_postgresql_uses_the_index(client):  # noqa: F811
    with app.state.engine.connect() as connection:
        if connection.dialect.name != "postgresql":
            pytest.skip("SQLite has no text index")
        connection.execute(text("SET enable_seqscan = off"))
        from app.search import contains_all
        from sqlalchemy import select
        stmt = select(DocumentPage.page_number).where(contains_all(["konu"], "postgresql"))
        sql = str(stmt.compile(connection, compile_kwargs={"literal_binds": True}))
        plan = "\n".join(connection.scalars(text("EXPLAIN " + sql.replace(":", "\\:"))))
        assert "ix_document_pages_search" in plan
