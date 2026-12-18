import json
import os
import secrets
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.backfill import fill_missing_metadata
from app.database import build_engine, upgrade_database
from app.main import ROOT, app
from app.models import Document, DocumentPage
from app.processing import process_document
from tests.test_pdf import sample, text_pdf


@pytest.fixture
def database_url(monkeypatch, tmp_path):
    monkeypatch.setenv("REDIS_URL", "")
    url = os.environ.get("TEST_DATABASE_URL")
    admin = None
    if url:
        # Only work inside a fresh, randomly named PostgreSQL schema.
        base = make_url(url)
        assert base.drivername == "postgresql+psycopg"
        schema = f"test_{uuid4().hex}"
        admin = create_engine(base)
        with admin.begin() as connection:
            connection.execute(text(f"CREATE SCHEMA {schema}"))
        url = base.update_query_dict(
            {"options": f"-csearch_path={schema}"}
        ).render_as_string(hide_password=False)
    else:
        url = f"sqlite:///{tmp_path / 'test.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(48))
    try:
        yield url
    finally:
        if admin is not None:
            with admin.begin() as connection:
                connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
            admin.dispose()


@pytest.fixture
def client(database_url):
    with TestClient(app) as c:
        yield c


def test_pre_alembic_library(database_url, tmp_path):
    engine = build_engine(database_url)
    uploads = tmp_path / "uploads"
    path = uploads / "1" / ("a" * 32 + ".pdf")
    path.parent.mkdir(parents=True)
    pdf = PdfWriter()
    for _ in range(3):
        pdf.add_blank_page(width=200, height=300)
    pdf.write(path)
    try:
        # Recreate the original unversioned schema, with one missing file.
        config = Config(ROOT / "alembic.ini")
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "0001")
            connection.execute(text("DROP TABLE alembic_version"))
            connection.execute(
                text(
                    "INSERT INTO users (id, email, password_hash) "
                    "VALUES (1, 'old@example.com', 'unused')"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO courses (id, name, user_id, created_at) "
                    "VALUES (1, 'Math', 1, CURRENT_TIMESTAMP)"
                )
            )
            for i, name in enumerate(["a", "b"], start=1):
                connection.execute(
                    text(
                        "INSERT INTO documents (id, title, filename, course_id, created_at) "
                        "VALUES (:id, 'Notes', :filename, 1, CURRENT_TIMESTAMP)"
                    ),
                    {"id": i, "filename": f"uploads/1/{name * 32}.pdf"},
                )
        upgrade_database(engine)
        upgrade_database(engine)
        with Session(engine) as db:
            assert db.get(Document, 1).page_count is None
            assert fill_missing_metadata(db, uploads) == (1, 1)
            assert fill_missing_metadata(db, uploads) == (0, 1)
            saved = db.get(Document, 1)
            assert saved.title == "Notes"
            assert saved.page_count == 3
            assert saved.size_bytes == path.stat().st_size
            assert db.get(Document, 2).size_bytes is None
    finally:
        engine.dispose()


def account(client, email="student@example.com"):
    data = {"email": email, "password": secrets.token_urlsafe(20)}
    registered = client.post("/register", json=data)
    assert registered.status_code == 201, registered.text
    assert set(registered.json()) == {"id", "email"}
    result = client.post("/login", json=data)
    assert result.status_code == 200, result.text
    return {"Authorization": "Bearer " + result.json()["access_token"]}


def course(client, h):
    result = client.post("/courses", headers=h, json={"name": "NLP"})
    assert result.status_code == 201
    return result.json()["id"]


def upload(client, h, cid):
    body = sample().getvalue()
    response = client.post(
        f"/courses/{cid}/documents",
        headers=h,
        files={"file": ("Çalışma.pdf", body, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    assert "filename" not in response.json()
    assert response.json()["page_count"] == 1
    assert response.json()["size_bytes"] == len(body)
    return response.json()["id"], body


def test_accounts(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/users/first").status_code == 404
    h = account(client)
    assert client.get("/me", headers=h).json()["email"] == "student@example.com"
    data = {"email": "Student@example.com", "password": "wrong-secret"}
    assert client.post("/register", json=data).status_code == 409
    assert client.post("/login", json=data).status_code == 401
    data["password"] = "X9a_45"
    result = client.post("/register", json=data)
    assert result.status_code == 422 and "X9a_45" not in result.text
    assert (
        client.get("/courses", headers={"Authorization": "Bearer broken"}).status_code
        == 401
    )
    assert client.get("/documents").status_code == 401


def test_ownership(client):
    a, b = account(client), account(client, "other@example.com")
    cid = course(client, a)
    did, body = upload(client, a, cid)
    assert client.get("/courses", headers=b).json() == []
    assert client.get("/documents", headers=b).json() == []
    assert (
        client.post(
            "/courses", json={"name": "Math", "user_id": 1}, headers=b
        ).status_code
        == 422
    )
    assert client.get(f"/documents?course_id={cid}", headers=b).status_code == 404
    assert (
        client.patch(f"/courses/{cid}", json={"name": "X"}, headers=b).status_code
        == 404
    )
    assert client.delete(f"/courses/{cid}", headers=b).status_code == 404
    assert (
        client.post(
            f"/courses/{cid}/documents", headers=b, files={"file": ("test.pdf", body)}
        ).status_code
        == 404
    )
    assert client.get(f"/documents/{did}/download", headers=b).status_code == 404
    assert (
        client.patch(f"/documents/{did}", headers=b, json={"title": "Y"}).status_code
        == 404
    )
    assert client.delete(f"/documents/{did}", headers=b).status_code == 404
    assert client.get(f"/documents/{did}/download", headers=a).content == body


def test_course_summary(client):
    owner = account(client)
    other = account(client, "other@example.com")
    upload(client, other, course(client, other))
    cid = course(client, owner)
    empty = course(client, owner)
    did, _ = upload(client, owner, cid)
    upload(client, owner, cid)

    def totals():
        rows = client.get("/courses", headers=owner).json()
        return [(r["id"], r["document_count"], r["total_pages"]) for r in rows]

    assert totals() == [(empty, 0, 0), (cid, 2, 2)]
    with Session(app.state.engine) as db:
        db.get(Document, did).page_count = 25
        db.commit()
    assert totals() == [(empty, 0, 0), (cid, 2, 26)]
    with Session(app.state.engine) as db:
        db.get(Document, did).page_count = None
        db.commit()
    assert totals() == [(empty, 0, 0), (cid, 2, None)]
    assert client.delete(f"/documents/{did}", headers=owner).status_code == 204
    assert totals() == [(empty, 0, 0), (cid, 1, 1)]


def test_document_search_and_pagination(client):
    h = account(client)
    cid = course(client, h)
    another = course(client, h)
    other = account(client, "other@example.com")
    private = course(client, other)
    with Session(app.state.engine) as db:
        rows = [
            (cid, "İŞLETME %_1", 25, 500),
            (cid, "İşletme 2", 36, 200),
            (cid, "IŞIK", None, None),
            (cid, "İşletme 3", 36, 100),
            (another, "İşletme 4", 30, 300),
            (private, "İşletme 5", 99, 900),
        ]
        for i, (course_id, title, pages, size) in enumerate(rows):
            db.add(
                Document(
                    course_id=course_id,
                    title=title,
                    filename=f"{i}.pdf",
                    page_count=pages,
                    size_bytes=size,
                )
            )
        db.commit()

    def search(**params):
        response = client.get("/documents", headers=h, params=params)
        assert response.status_code == 200, response.text
        titles = [row["title"] for row in response.json()]
        return int(response.headers["X-Total-Count"]), titles

    assert search(q=" işletme ", sort="oldest", page_size=1) == (4, ["İŞLETME %_1"])
    assert search(q="%_") == (1, ["İŞLETME %_1"])
    assert search(q="ışık") == (1, ["IŞIK"])
    assert search(q="isik") == (0, [])
    assert search(sort="size", page_size=2) == (5, ["İŞLETME %_1", "İşletme 4"])
    assert search(sort="pages", page=5, page_size=1) == (5, ["IŞIK"])
    filters = dict(course_id=cid, min_pages=30, q="iş", sort="pages", page_size=1)
    assert search(page=1, **filters) == (2, ["İşletme 3"])
    assert search(page=2, **filters) == (2, ["İşletme 2"])
    assert search(page=3, **filters) == (2, [])
    for params in ({"page": 0}, {"page_size": 101}, {"sort": "bad"}, {"min_pages": 0}):
        assert client.get("/documents", headers=h, params=params).status_code == 422


def test_page_reader_and_ownership(client):
    h = account(client)
    other = account(client, "other@example.com")
    cid = course(client, h)
    result = client.post(
        f"/courses/{cid}/documents", headers=h, files={"file": ("a.pdf", text_pdf())}
    )
    assert result.json()["text_status"] == "queued"
    assert "text_job" not in result.json()
    did = result.json()["id"]
    url = f"/documents/{did}"
    assert client.get("/documents", headers=h).json()[0]["text_status"] == "ready"
    for n, expected in enumerate(["First page", "", "Last page"], 1):
        page = client.get(f"{url}/pages/{n}", headers=h)
        assert page.json() == {"content": expected, "page_number": n, "is_ocr": False}
        assert "no-store" in page.headers["cache-control"]
    assert client.get(f"{url}/pages/4", headers=h).status_code == 404
    assert client.get(f"{url}/pages/1", headers=other).status_code == 404
    assert client.post(f"{url}/process", headers=other).status_code == 404
    assert client.post(f"{url}/process", headers=h).status_code == 409
    assert client.delete(url, headers=h).status_code == 204
    with Session(app.state.engine) as db:
        assert db.get(DocumentPage, (did, 1)) is None


def test_study_uses_only_owned_selected_pages(client, monkeypatch):
    h = account(client)
    other = account(client, "other@example.com")
    cid = course(client, h)
    upload_pdf = client.post(
        f"/courses/{cid}/documents", headers=h, files={"file": ("notes.pdf", text_pdf())}
    )
    url = f"/documents/{upload_pdf.json()['id']}/study"
    source = "Bitkiler ışık enerjisini kullanır. Kökler topraktan su alır. Yapraklar gaz alışverişini sağlar."
    with Session(app.state.engine) as db:
        db.get(DocumentPage, (upload_pdf.json()["id"], 3)).content = source
        db.commit()
    calls = []
    questions = [
        {"source_id": 1, "term": "ışık"},
        {"source_id": 2, "term": "topraktan"},
        {"source_id": 3, "term": "uydurma"},
    ]

    def fake_model(instructions, source, schema):
        calls.append(json.loads(source))
        assert schema["$defs"]["DraftQuestion"]["properties"]["source_id"]["enum"] == [1, 2, 3]
        return json.dumps({"summary": "Kısa özet", "questions": questions})

    monkeypatch.setattr("app.study.generate", fake_model)
    selection = {"first_page": 2, "last_page": 3}
    assert client.post(url, json=selection).status_code == 401
    assert client.post(url, json=selection, headers=other).status_code == 404
    for start, end in ((0, 3), (3, 2), (2, 2), (1, 4)):
        body = {"first_page": start, "last_page": end}
        assert client.post(url, json=body, headers=h).status_code == 422
    assert not calls
    result = client.post(url, json=selection, headers=h)
    assert result.status_code == 200
    cards = result.json()["questions"]
    assert len(cards) == 3
    assert cards[0]["question"] == "Bitkiler ____ enerjisini kullanır."
    for card in cards:
        assert card["page"] == 3 and card["quote"] in source
        assert card["question"].replace("____", card["answer"]) == card["quote"]
    assert "no-store" in result.headers["cache-control"]
    assert len(calls) == 1 and " ".join(calls[0].values()) == source
    questions[0]["source_id"] = 5
    assert client.post(url, json=selection, headers=h).status_code == 502
    questions.pop()
    assert client.post(url, json=selection, headers=h).status_code == 502
    monkeypatch.setattr("app.study.MAX_CHARS", 2)
    assert client.post(url, json=selection, headers=h).status_code == 413


def test_failed_extraction_can_retry(client, monkeypatch):
    h = account(client)
    cid = course(client, h)
    with monkeypatch.context() as patch:
        def fail(_path):
            raise ValueError("Unreadable")

        patch.setattr("app.processing.extract_pages", fail)
        result = client.post(
            f"/courses/{cid}/documents", headers=h, files={"file": ("a.pdf", text_pdf())}
        )
    did = result.json()["id"]
    assert client.get("/documents", headers=h).json()[0]["text_status"] == "failed"
    with Session(app.state.engine) as db:
        previous_job = db.get(Document, did).text_job
    assert client.post(f"/documents/{did}/process", headers=h).status_code == 202
    process_document(app.state.engine, app.state.uploads, did, previous_job)
    with Session(app.state.engine) as db:
        assert db.get(Document, did).text_status == "ready"
        assert db.get(DocumentPage, (did, 3)).content == "Last page"


def test_duplicate_jobs_and_deleted_document(client, monkeypatch):
    h = account(client)
    jobs = []
    monkeypatch.setattr("app.documents.dispatch", lambda *args: jobs.append(args))
    cid = course(client, h)
    did, _ = upload(client, h, cid)
    assert client.post(f"/documents/{did}/process", headers=h).status_code == 409
    process_document(*jobs[0])
    process_document(*jobs[0])
    assert client.get("/documents", headers=h).json()[0]["text_status"] == "no_text"
    did, _ = upload(client, h, cid)
    assert client.delete(f"/documents/{did}", headers=h).status_code == 204
    process_document(*jobs[1])
    with Session(app.state.engine) as db:
        assert db.get(Document, did) is None


def test_lifecycle(client):
    h = account(client)
    cid = course(client, h)
    assert (
        client.patch(f"/courses/{cid}", json={"name": "Language"}, headers=h).json()[
            "name"
        ]
        == "Language"
    )
    did, body = upload(client, h, cid)
    saved = client.get(f"/documents?course_id={cid}", headers=h).json()[0]
    assert saved["title"] == "Çalışma"
    assert saved["page_count"] == 1
    assert saved["size_bytes"] == len(body)
    assert client.delete(f"/courses/{cid}", headers=h).status_code == 409
    assert (
        client.patch(
            f"/documents/{did}", headers=h, json={"title": "Ders 2"}
        ).status_code
        == 200
    )
    with Session(app.state.engine) as db:
        doc = db.get(Document, did)
        doc.filename = doc.filename.replace("/", "\\")
        db.commit()
    response = client.get(f"/documents/{did}/download", headers=h)
    assert response.content == body
    assert "Ders%202" in response.headers["content-disposition"]
    assert client.delete(f"/documents/{did}", headers=h).status_code == 204
    assert not list(app.state.uploads.rglob("*.pdf"))
    assert client.delete(f"/courses/{cid}", headers=h).status_code == 204
    assert client.get("/courses", headers=h).json() == []


def test_reject_invalid_upload(client, monkeypatch):
    h = account(client)
    cid = course(client, h)
    url = f"/courses/{cid}/documents"
    assert (
        client.post(url, headers=h, files={"file": ("a.pdf", b"not a pdf")}).status_code
        == 400
    )
    monkeypatch.setattr("app.documents.MAX_BYTES", 20)
    assert (
        client.post(
            url, headers=h, files={"file": ("a.pdf", sample().getvalue())}
        ).status_code
        == 413
    )
    assert not list(app.state.uploads.rglob("*.pdf"))
    assert client.get("/documents", headers=h).json() == []


def test_failed_commit_removes_file(client, monkeypatch):
    h = account(client)
    cid = course(client, h)

    def failed_commit(self):
        raise RuntimeError("Simulated database failure")

    monkeypatch.setattr(Session, "commit", failed_commit)
    with pytest.raises(RuntimeError, match="Simulated"):
        upload(client, h, cid)
    assert not list(app.state.uploads.rglob("*.pdf"))
    assert client.get("/documents", headers=h).json() == []
