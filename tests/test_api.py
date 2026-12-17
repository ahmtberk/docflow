import os
import secrets
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.main import app
from app.models import Document
from tests.test_pdf import sample


@pytest.fixture
def client(monkeypatch, tmp_path):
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
        with TestClient(app) as c:
            yield c
    finally:
        if admin is not None:
            with admin.begin() as connection:
                connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
            admin.dispose()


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
    assert (
        client.get(f"/documents?course_id={cid}", headers=h).json()[0]["title"]
        == "Çalışma"
    )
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
