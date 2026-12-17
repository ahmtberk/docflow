"""Install the two Tesseract language models into this Python environment."""

import hashlib
import sys
from pathlib import Path
from urllib.request import urlopen

MODELS = {
    "tur": "7393381111e1152420fc4092cb44eef4237580d21b92bf30d7d221aad192c6b7",
    "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
}


def main():
    folder = Path(sys.prefix) / "tessdata"
    folder.mkdir(exist_ok=True)
    for language, digest in MODELS.items():
        path = folder / f"{language}.traineddata"
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            continue
        url = f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/{path.name}"
        with urlopen(url, timeout=45) as response:
            data = response.read(10_000_000)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Invalid model checksum for {language}")
        path.write_bytes(data)


if __name__ == "__main__":
    main()
