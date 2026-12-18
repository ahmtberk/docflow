"""Run one local, authenticated llama.cpp instance per study request."""

import json
import secrets
import socket
import subprocess
import time
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException as HTTPError
from pathlib import Path
from threading import Lock

from fastapi import HTTPException

HOME = Path(__file__).resolve().parents[1] / ".venv" / "llama"
SERVER = HOME / "llama-server.exe"
MODEL = HOME / "Qwen3.5-2B-Q4_K_M.gguf"
HOST = "127.0.0.1"
_busy = Lock()


def request(port, key, path, payload=None):
    conn = HTTPConnection(HOST, port, timeout=180 if payload else 2)
    try:
        body = json.dumps(payload, ensure_ascii=False).encode() if payload else None
        conn.request(
            "POST" if body else "GET", path, body,
            {"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        )
        response = conn.getresponse()
        return response.status, json.loads(response.read())
    finally:
        conn.close()


@contextmanager
def local_server():
    if not SERVER.is_file() or not MODEL.is_file():
        raise HTTPException(503, "Local model is not installed")
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    key = secrets.token_hex(32)
    command = [
        str(SERVER), "-m", str(MODEL), "--host", HOST, "--port", str(port),
        "--api-key", key, "--no-webui", "--parallel", "1", "--ctx-size", "12288",
        "--device", "Vulkan0", "--reasoning", "off", "--jinja", "--no-warmup",
        "--no-context-shift",
    ]
    process = subprocess.Popen(
        command, cwd=HOME, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and process.poll() is None:
            try:
                if request(port, key, "/health")[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(0.25)
        else:
            raise HTTPException(503, "Local model failed to start")
        yield port, key
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()


def generate(instructions: str, source: str, schema: dict) -> str:
    if not _busy.acquire(blocking=False):
        raise HTTPException(429, "Local model is busy")
    try:
        with local_server() as (port, key):
            status, result = request(port, key, "/v1/chat/completions", {
                "messages": [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": source},
                ],
                "temperature": 0.2,
                "max_tokens": 1000,
                "chat_template_kwargs": {"enable_thinking": False},
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "study_guide", "schema": schema},
                },
            })
            if status == 400 and "context" in str(result.get("error", {})).lower():
                raise HTTPException(413, "Select fewer pages")
            if status != 200:
                raise HTTPException(502, "Invalid study guide")
            return result["choices"][0]["message"]["content"]
    except TimeoutError:
        raise HTTPException(504, "Local model timed out") from None
    except (ValueError, KeyError, TypeError, IndexError, OSError, HTTPError):
        raise HTTPException(502, "Invalid study guide") from None
    finally:
        _busy.release()
