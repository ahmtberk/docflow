"""Turn page text into vectors that place equal meanings close together.

The model reads Turkish and English, so a Turkish question can find an English page.
It is optional. Without it, search falls back to matching words.
"""

import logging
import re
import sys
from functools import lru_cache
from pathlib import Path
from threading import Lock

from sqlalchemy import Engine, delete, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import DocumentPage, PageVector

HOME = Path(sys.prefix) / "search-model"
CHUNK_CHARS = 1200
MIN_CHARS = 20
BATCH = 4
logger = logging.getLogger(__name__)
_loading = Lock()


def installed() -> bool:
    return (HOME / "model.onnx").is_file() and (HOME / "tokenizer.json").is_file()


@lru_cache(maxsize=1)
def _load():
    import onnxruntime
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(HOME / "tokenizer.json"))
    tokenizer.enable_truncation(512)
    tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
    options = onnxruntime.SessionOptions()
    # The arena would keep the memory of the largest batch for good.
    options.enable_cpu_mem_arena = False
    session = onnxruntime.InferenceSession(
        str(HOME / "model.onnx"), options, providers=["CPUExecutionProvider"]
    )
    return tokenizer, session


def embed(texts: list[str], kind: str) -> list[bytes]:
    """Return one normalized float32 vector per text. The model expects a kind."""
    import numpy as np

    with _loading:
        tokenizer, session = _load()
    vectors = []
    for start in range(0, len(texts), BATCH):
        batch = tokenizer.encode_batch(
            [f"{kind}: {text}" for text in texts[start:start + BATCH]]
        )
        ids = np.array([item.ids for item in batch], dtype=np.int64)
        mask = np.array([item.attention_mask for item in batch], dtype=np.int64)
        hidden = session.run(None, {
            "input_ids": ids,
            "attention_mask": mask,
            "token_type_ids": np.zeros_like(ids),
        })[0]
        # Average the real tokens and ignore padding.
        mean = (hidden * mask[..., None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)
        mean /= np.linalg.norm(mean, axis=1, keepdims=True)
        vectors += [vector.astype("<f4").tobytes() for vector in mean]
    return vectors


def chunks(content: str) -> list[str]:
    """Split a long page between words, because the model reads 512 tokens at most."""
    text = re.sub(r"\s+", " ", content).strip()
    parts = []
    while len(text) > CHUNK_CHARS:
        cut = text.rfind(" ", CHUNK_CHARS // 2, CHUNK_CHARS)
        cut = cut if cut > 0 else CHUNK_CHARS
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    parts.append(text)
    return [part for part in parts if len(part) >= MIN_CHARS]


def embed_document(engine: Engine, document_id: int) -> bool:
    """Replace the vectors of one document. A failure leaves its text usable."""
    if not installed():
        return False
    try:
        with Session(engine) as db:
            pages = db.execute(
                select(DocumentPage.page_number, DocumentPage.content)
                .where(DocumentPage.document_id == document_id)
                .order_by(DocumentPage.page_number)
            ).all()
        sources = [
            (number, index, part)
            for number, content in pages
            for index, part in enumerate(chunks(content))
        ]
        if not sources:
            return False
        # No database connection is held while the model runs.
        vectors = embed([part for _, _, part in sources], "passage")
        with engine.begin() as connection:
            connection.execute(
                delete(PageVector).where(PageVector.document_id == document_id)
            )
            connection.execute(insert(PageVector), [
                {
                    "document_id": document_id, "page_number": number,
                    "chunk": index, "vector": vector,
                }
                for (number, index, _), vector in zip(sources, vectors, strict=True)
            ])
        return True
    except IntegrityError:
        return False  # The document was deleted meanwhile.
    except Exception as exc:
        # Database exceptions may contain document text. Log only the error type.
        logger.error("Embedding failed for %s (%s)", document_id, type(exc).__name__)
        return False


def nearest(rows: list[tuple[int, int, int, bytes]], question: str, limit: int):
    """Return the best (document, page, chunk) for each of the closest pages."""
    import numpy as np

    if not rows:
        return []
    matrix = np.frombuffer(b"".join(row[3] for row in rows), dtype="<f4")
    matrix = matrix.reshape(len(rows), -1)
    query = np.frombuffer(embed([question], "query")[0], dtype="<f4")
    found = {}
    # The vectors have length one, so the dot product equals cosine similarity.
    for index in np.argsort(-(matrix @ query), kind="stable"):
        document_id, page_number, chunk, _ = rows[index]
        found.setdefault((document_id, page_number), chunk)
        if len(found) == limit:
            break
    return [(*page, chunk) for page, chunk in found.items()]
