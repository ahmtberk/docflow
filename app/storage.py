import re
from pathlib import Path

from fastapi import HTTPException

from app.models import Document


def file_path(root: Path, doc: Document) -> Path:
    # Existing records use uploads\<course_id>\<uuid>.pdf on Windows.
    name = doc.filename.replace("\\", "/")
    prefix = f"uploads/{doc.course_id}/"
    if not name.startswith(prefix) or not re.fullmatch(
        r"[a-f0-9]{32}\.pdf", name[len(prefix) :]
    ):
        raise HTTPException(404, "File not found")
    path = root / str(doc.course_id) / name[len(prefix) :]
    if path.resolve() != path:
        raise HTTPException(404, "File not found")
    return path
