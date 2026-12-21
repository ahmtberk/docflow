# DocFlow

A private course library built with FastAPI, SQLAlchemy and PostgreSQL. Students can organise PDFs by course, search titles and page text, read extracted text page by page and download the original documents. The Turkish web interface uses the same REST API as the interactive API docs.

## Try it locally

Install Python 3.12. Open this folder in VS Code and run the following command in the terminal on Windows.

```powershell
py run.py
```

On macOS and Linux use `python3 run.py`. The launcher installs the pinned dependencies into `.venv`. If no `.env` exists it creates a random JWT secret and uses a separate SQLite demo database with files under `uploads/demo`. The first run needs internet access. Stop the server with Ctrl+C.

1. Open [DocFlow](http://127.0.0.1:8000), choose **Kayıt ol** and enter an email and a password of at least eight characters.
2. Select **Ders ekle**, name a course, then choose **PDF yükle**. When the PDF has been processed, choose **Metni oku** to read its text.
3. Sign out and create a second account. Its library starts empty.

To debug, stop the server, install the Python and Python Debugger extensions in VS Code, select the interpreter in `.venv` and press F5. The provided launch configuration starts Uvicorn without the reloader so breakpoints stay in a single process.

## Local AI study guides (optional)

On Windows x64 with a Vulkan-capable GPU, run the following once from the project root after the first local launch.

```powershell
py scripts/setup_ai.py
```

The installer verifies SHA-256 hashes for [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13465) and [Qwen3.5-2B Q4_K_M](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF). Allow about 1.4 GB for the downloads in `.venv/llama`. The local model is optional and is not bundled in the Compose image.

Open **Özet ve sorular** on a processed PDF, select a page range and click **Hazırla**. The model summarizes the material and suggests terms to hide. The API creates three fill-in-the-blank questions using terms present in the source, falling back to words from the text if a suggestion is missing. Expand a question to see the answer and open **Kaynak** to check its original page. Model summaries can be inaccurate. Excerpts reproduce any OCR errors.

The API checks document ownership before reading pages. Requests are limited to 50 consecutive pages, 18,000 characters and 250 excerpts. Shorten the range for dense material. The app runs one local model request at a time, using an authenticated loopback connection. It terminates the model process after generation and does not store the guide. The library and OCR still work without the model.

## Use PostgreSQL

Create a database named `docflow` if you have no database yet. The local app applies pending Alembic migrations on startup. Changing the database URL does not copy data between databases.

Run the local launcher once and stop it. Keep the generated secret in `.env` and change these two lines. Replace the placeholder with the URL-encoded password of your database account.

```dotenv
DATABASE_URL=postgresql+psycopg://postgres:CHANGE_ME@localhost:5432/docflow
UPLOAD_DIR=uploads
```

Alternatively, copy `.env.example` to `.env` before first launch and generate a secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Shell environment variables override the file. Keep secrets and PDFs out of Git.

For an existing installation, back up the database and files together. Set `UPLOAD_DIR` to the full path of your original uploads folder (forward slashes work on Windows). The application reads the original UUID-based paths with either slash convention. Older courses belong to the user recorded in `courses.user_id`. The prototype assigned every course to user 1. Verify that ownership before making the data available to other people. Creating a new account will not move those courses.

## Run with Docker Compose

With Python and Docker Compose available, run these commands from the repository root.

```powershell
python scripts/docker_env.py
docker compose --env-file .env.docker up --build --wait
```

Open [the containerized app](http://127.0.0.1:8001). It starts with its own PostgreSQL database and PDF volume. The local app on port 8000 keeps its existing data. Keep the generated `.env.docker` with the volumes. Running the helper again preserves the existing secrets. Stop the containers with `docker compose --env-file .env.docker down`.

## Background extraction and OCR

The launcher and Docker build fetch the Turkish and English [Tesseract models](https://github.com/tesseract-ocr/tessdata_fast) and verify their SHA-256 hashes. For manual installations, run `python scripts/setup_ocr.py` within the virtual environment. Recognition runs locally. Image-only pages are rendered with PDFium and read with Tesseract. Check OCR text against the original when numbers, formulas or layout matter.

After an upload commits, FastAPI schedules extraction in the background. Without `REDIS_URL`, this runs in the API process. Compose starts a separate Redis broker and Celery worker by default. The broker receives only a document ID and a job ID. To use your own Redis instance, set `REDIS_URL` in `.env`, restart the API and run `python -m celery -A app.worker:celery worker --pool=solo --loglevel=INFO` from the same environment with access to the same database and upload directory.

Revisions `0004` and `0005` add extraction state and page text. Revision `0006` adds the normalized text used for search and fills it for existing pages, so the first start after an upgrade can take longer. For older files, run `python -m app.process_existing` after applying migrations. Extraction preserves page numbers, skips completed jobs and caps input at 2,500 pages and output at 5 million characters per document. The UI allows retrying failed jobs and jobs that remain queued or processing for ten minutes. Deleting a document removes its extracted pages through a foreign key cascade.

## Database migrations and older PDFs

Revision `0001` creates the original tables if needed. Revision `0002` adds `size_bytes` and `page_count` to `documents`. New uploads save both values during validation. Old documents have null values until you run the optional backfill from the project root with the app stopped.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.backfill
.\.venv\Scripts\python.exe -m alembic current
```

The backfill reads local PDFs, skips missing or invalid files and can be run again. The library shows available metadata under each title. For future model changes, generate a revision with `python -m alembic revision --autogenerate -m "describe the change"` in the activated environment and review it before restarting the app.

## Course totals

`GET /courses` returns `document_count` and `total_pages` for each course owned by the signed-in user. Empty courses return zero for both values. When a PDF lacks a page count, the course total is null and the UI shows only the document count.

Compare [the SQL example](sql/course_summary.sql) with [list_courses](app/courses.py). Revision `0003` adds indexes on `courses.user_id` and `documents.course_id` for the ownership filter and join.

## How a request works

- `app/main.py` initialises the database and mounts the routes and web interface.
- `app/auth.py` verifies Argon2 hashes and resolves the signed JWT subject to a user. Tokens last 30 minutes. The web UI keeps the token in memory, so refreshing the page signs you out. Logging out clears the browser token and does not invalidate an already copied token.
- `app/courses.py` scopes course queries to the authenticated account. `app/documents.py` joins a document to its course to check ownership. Requests for another account's records return 404.
- `app/pdf_validation.py` checks the filename, size, header, encryption and page structure. The server chooses a random storage name. A failed database commit removes the newly created file.
- A course with files cannot be deleted. Document deletion commits the database change first. Failed disk cleanup is logged for manual recovery.

## API

Use [Swagger UI](http://127.0.0.1:8000/docs). Call `POST /login` with a JSON email and password. Copy the returned `access_token` into **Authorize**. The web app calls these routes directly.

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/health` | Check database connectivity |
| POST | `/register`, `/login` | Create an account or issue an access token |
| GET | `/me` | Show the current account |
| GET, POST | `/courses` | List or create courses |
| PATCH, DELETE | `/courses/{id}` | Rename or delete an empty course |
| POST | `/courses/{id}/documents` | Upload one PDF in multipart field `file` |
| GET | `/documents` | Return a page of matching documents and the `X-Total-Count` header |
| GET | `/documents/{id}/download` | Download an owned PDF |
| GET | `/documents/{id}/pages/{page_number}` | Read one page of text and its OCR flag, starting at page 1 |
| POST | `/documents/{id}/study` | Generate a Turkish summary and three questions with source excerpts. Example body `{"first_page": 1, "last_page": 3}` |
| POST | `/documents/{id}/process` | Queue an unprocessed PDF or retry a failed, empty or stale job |
| PATCH, DELETE | `/documents/{id}` | Rename or remove a document |

### Document search

`GET /documents?course_id=1&q=ders&min_pages=25&sort=pages&page=1&page_size=10` finds titles containing “ders” within one course, with at least 25 pages. The title match uses Turkish casing and treats `%` and `_` literally. Omit `course_id` to search all of your courses.

The API returns an array. Clients that previously fetched all documents in one request should now request successive pages until they reach the matching count in `X-Total-Count`. Page numbers start at 1. The API defaults to 20 documents per page and allows 1–100. The web app requests 10. Sorting supports `newest` (default), `oldest`, `pages` and `size`. Both numeric sorts use descending order with unknown values last.

### Search inside PDFs

`GET /search?q=normalizasyon&course_id=1&min_pages=25&page=1&page_size=10` returns the pages that contain every word of the query, newest document first, each with a short excerpt. `X-Total-Count` holds the number of matching pages. A query needs at least one word of two letters.

Each query word matches the beginning of a word, so “normalizasyon” also finds “normalizasyonun”. Case and accents are ignored: “IŞIK”, “ışık” and “isik” are equal. `document_pages.search_text` stores the normalized words, so SQLite and PostgreSQL follow the same rules. PostgreSQL uses a GIN index on that column. SQLite scans the pages. The other number of an English noun also matches, so “query” finds “queries”.

Results are not ranked by relevance. Words split by a hyphen at the end of a line are not joined, and only the first 100,000 characters of a page are indexed.

### Search by meaning (optional)

Word search cannot find an English page from a Turkish question. Install a multilingual model once (about 135 MB, CPU only), then add the documents you already have.

```powershell
.\.venv\Scripts\python.exe scripts/setup_search.py
.\.venv\Scripts\python.exe -m app.embed_existing
```

The model is an int8 ONNX export of [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small), pinned by revision and SHA-256. The Docker image includes it. New PDFs are indexed in the background after text extraction, and no text leaves the machine. `GET /search/similar?q=normalizasyon nedir&limit=5` returns the closest pages of the signed-in user. Without the model it returns 503 and the web app shows word matches only.

Measured on [XQuAD](https://github.com/google-deepmind/xquad) with the code in this repository, 1,190 Turkish questions against 240 English paragraphs: the right paragraph came first for 74% and was in the first five for 92%. Word search found none of them. These are encyclopedia paragraphs, so results on lecture slides may differ. Single ambiguous words such as “dizin” work less well than full questions.

Vectors are stored as plain bytes and compared in memory, which took about 10 ms for 10,000 page parts and needs no database extension. A much larger library would need a vector index such as pgvector. There is always a closest page, so a result does not prove that the topic is in your documents.

## Tests

After running the launcher, use the virtual environment in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Tests default to disposable SQLite databases. For PostgreSQL, set `TEST_DATABASE_URL` to a separate test database using the `postgresql+psycopg` driver. Each test creates and removes a unique schema. The database role needs permission to create schemas.

The [GitHub Actions workflow](.github/workflows/tests.yml) runs the suite against SQLite and PostgreSQL, builds the Docker image, starts both services, checks the health endpoint and verifies that migrations match the models.

## Scope

This is a local portfolio application. The 20 MiB PDF limit is checked after multipart parsing. For an internet deployment, enforce body limits at the reverse proxy, isolate file parsing and malware scanning, add TLS, rate limits and storage quotas, and run migrations once before starting multiple workers. No external AI services are called.
