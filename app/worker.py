"""Start with python -m celery -A app.worker:celery worker --pool=solo."""

import os
from pathlib import Path

from celery import Celery
from dotenv import load_dotenv

from app.database import build_engine
from app.processing import process_document

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", interpolate=False)
celery = Celery("docflow", broker=os.environ["REDIS_URL"])
celery.conf.update(
    task_default_queue="docflow.pdf",
    task_ignore_result=True,
    worker_prefetch_multiplier=1,
    broker_transport_options={"socket_connect_timeout": 3, "socket_timeout": 5},
)


@celery.task(name="docflow.extract_pdf")
def extract_pdf(document_id: int, job: str):
    engine = build_engine(os.environ["DATABASE_URL"])
    uploads = (ROOT / os.getenv("UPLOAD_DIR", "uploads")).resolve()
    try:
        process_document(engine, uploads, document_id, job)
    finally:
        engine.dispose()
