"""Set up an isolated local environment and run DocFlow on loopback."""

import hashlib
import os
import secrets
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"


def main():
    if sys.version_info < (3, 11):  # noqa: UP036
        raise SystemExit("Use Python 3.11 or newer (tested with Python 3.12).")
    os.chdir(ROOT)
    python = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        venv.create(ENV, with_pip=True)
    stamp = ENV / ".docflow-requirements"
    digest = hashlib.sha256((ROOT / "requirements.txt").read_bytes()).hexdigest()
    if not stamp.exists() or stamp.read_text() != digest:
        subprocess.run(
            [str(python), "-m", "pip", "install", "-r", "requirements.txt"], check=True
        )
        stamp.write_text(digest)
    subprocess.run([str(python), "scripts/setup_ocr.py"], check=True)
    if not (ROOT / ".env").exists():
        with (ROOT / ".env").open("x", encoding="utf-8") as config:
            config.write(
                "DATABASE_URL=sqlite:///./demo.db\n"
                f"JWT_SECRET={secrets.token_urlsafe(48)}\n"
                "UPLOAD_DIR=uploads/demo\n"
            )
        print("Created a local SQLite demo. See README.md for PostgreSQL.")
    print("DocFlow: http://127.0.0.1:8000", flush=True)
    try:
        result = subprocess.run(
            [
                str(python),
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
                "--reload",
                "--reload-dir",
                "app",
            ],
            check=False,
        )
        return result.returncode
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
