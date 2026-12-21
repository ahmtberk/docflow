import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app import auth, courses, documents, search, study
from app.database import build_engine, upgrade_database

ROOT = Path(__file__).resolve().parent.parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_dotenv(ROOT / ".env", interpolate=False)
    url = os.getenv("DATABASE_URL")
    secret = os.getenv("JWT_SECRET", "")
    if not url or "CHANGE_ME" in url or len(secret) < 32:
        raise RuntimeError(
            "Set DATABASE_URL and a random JWT_SECRET in .env. See README.md."
        )
    app.state.secret = secret
    app.state.uploads = (ROOT / os.getenv("UPLOAD_DIR", "uploads")).resolve()
    app.state.uploads.mkdir(parents=True, exist_ok=True)
    app.state.engine = build_engine(url)
    try:
        upgrade_database(app.state.engine)
        yield
    finally:
        app.state.engine.dispose()


app = FastAPI(title="DocFlow", version="1.0.0", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(courses.router)
app.include_router(documents.router)
app.include_router(search.router)
app.include_router(study.router)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # Pydantic can include the original input, including a password, in errors.
    details = [
        {"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": details})


@app.get("/health")
def health_check(db: auth.DB):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(ROOT / "app" / "web" / "index.html")


app.mount("/assets", StaticFiles(directory=ROOT / "app" / "web"), name="assets")
