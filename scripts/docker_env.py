"""Generate independent local Compose secrets once, without changing .env."""

from pathlib import Path
from secrets import token_hex

path = Path(__file__).resolve().parents[1] / ".env.docker"
if not path.exists():
    with path.open("x", encoding="utf-8") as config:
        config.write(f"DOCFLOW_DB_PASSWORD={token_hex(32)}\n")
        config.write(f"DOCFLOW_JWT_SECRET={token_hex(48)}\n")
