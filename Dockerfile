FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/docflow
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY scripts/setup_ocr.py scripts/
RUN python scripts/setup_ocr.py
COPY scripts/setup_search.py scripts/
RUN python scripts/setup_search.py
RUN useradd --system --uid 10001 docflow && mkdir -p /data/uploads && chown -R docflow /data
COPY alembic.ini .
COPY migrations/ migrations/
COPY app/ app/
USER docflow
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
