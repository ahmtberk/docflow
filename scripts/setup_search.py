"""Install the optional multilingual model for search by meaning (about 135 MB)."""

import hashlib
import shutil
import sys
from pathlib import Path
from urllib.request import urlopen

# An int8 ONNX export of intfloat/multilingual-e5-small, pinned to one revision.
SOURCE = (
    "https://huggingface.co/Xenova/multilingual-e5-small/resolve/"
    "761b726dd34fb83930e26aab4e9ac3899aa1fa78"
)
FILES = {
    "tokenizer.json": (
        "tokenizer.json",
        "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    ),
    "model.onnx": (
        "onnx/model_quantized.onnx",
        "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
    ),
}


def checksum(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    folder = Path(sys.prefix) / "search-model"
    folder.mkdir(exist_ok=True)
    for name, (remote, digest) in FILES.items():
        path = folder / name
        if path.is_file() and checksum(path) == digest:
            continue
        partial = path.with_suffix(path.suffix + ".part")
        with urlopen(f"{SOURCE}/{remote}", timeout=60) as response:
            with partial.open("wb") as output:
                shutil.copyfileobj(response, output, length=1024 * 1024)
        if checksum(partial) != digest:
            partial.unlink()
            raise ValueError(f"Invalid checksum for {name}")
        partial.replace(path)
    print("Search model ready. Run python -m app.embed_existing for older documents.")


if __name__ == "__main__":
    main()
