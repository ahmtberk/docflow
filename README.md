# DocFlow

A private course library built with FastAPI, SQLAlchemy and PostgreSQL. Students can organise PDFs by course, search by title, rename files and download the original documents. The Turkish web interface uses the same REST API as the interactive API docs.

## Try it locally

Install Python 3.12. Open this folder in VS Code and run the following command in the terminal on Windows.

```powershell
py run.py
```

On macOS and Linux use `python3 run.py`. The launcher installs the pinned dependencies into `.venv`. If no `.env` exists it creates a random JWT secret and uses a separate SQLite demo database with files under `uploads/demo`. The first run needs internet access. Stop the server with Ctrl+C.

1. Open [DocFlow](http://127.0.0.1:8000), choose **Kayıt ol** and enter an email and a password of at least eight characters.
2. Select **Ders ekle**, name a course, then choose **PDF yükle**. Try searching by title, renaming and downloading a file.
3. Sign out and create a second account. Its library starts empty.

To debug, stop the server, install the Python and Python Debugger extensions in VS Code, select the interpreter in `.venv` and press F5. The provided launch configuration starts Uvicorn without the reloader so breakpoints stay in a single process.

## Use PostgreSQL

Create a database named `docflow` if you have no database yet. The application creates missing tables on startup. It does not drop existing tables, migrate schema changes or reassign historical data.

Run the local launcher once and stop it. Keep the generated secret in `.env` and change these two lines. Replace the placeholder with the URL-encoded password of your database account.

```dotenv
DATABASE_URL=postgresql+psycopg://postgres:CHANGE_ME@localhost:5432/docflow
UPLOAD_DIR=uploads
```

Alternatively, copy `.env.example` to `.env` before first launch and generate a secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Shell environment variables override the file. Keep secrets and PDFs out of Git.

For an existing installation, back up the database and files together. Set `UPLOAD_DIR` to the full path of your original uploads folder (forward slashes work on Windows). The application reads the original UUID-based paths with either slash convention. Older courses belong to the user recorded in `courses.user_id`. The prototype assigned every course to user 1. Verify that ownership before making the data available to other people. Creating a new account will not move those courses.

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
| GET | `/documents` | List documents, optionally with `?course_id=1` |
| GET | `/documents/{id}/download` | Download an owned PDF |
| PATCH, DELETE | `/documents/{id}` | Rename or remove a document |

## Tests

After running the launcher, use the virtual environment in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Tests default to disposable SQLite databases. For PostgreSQL, set `TEST_DATABASE_URL` to a separate test database using the `postgresql+psycopg` driver. Each test creates and removes a unique schema. The database role needs permission to create schemas.

## Scope

This is a local portfolio application. The 20 MiB PDF limit is checked after multipart parsing. For an internet deployment, enforce body limits at the reverse proxy, isolate file parsing and malware scanning, add TLS, rate limits and storage quotas, and plan database migrations and backups. Search covers titles only. No external AI services are called.
