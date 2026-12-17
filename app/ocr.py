"""Local OCR for image-only pages. PDFium calls must not overlap in a process."""

import os
import sys
from pathlib import Path
from threading import Lock

_lock = Lock()


def read_scans(path: Path, indices: list[int]):
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    import pypdfium2 as pdfium
    from tesserocr import PyTessBaseAPI

    models = Path(sys.prefix) / "tessdata"
    with _lock, pdfium.PdfDocument(path) as pdf, PyTessBaseAPI(
        path=str(models), lang="tur+eng"
    ) as ocr:
        for index in indices:
            page = pdf[index]
            try:
                # Cap the long edge to bound the memory needed for a scan.
                scale = min(2.5, 2200 / max(page.get_size()))
                bitmap = page.render(scale=scale, grayscale=True)
                try:
                    ocr.SetImage(bitmap.to_pil())
                    yield index, ocr.GetUTF8Text().replace("\x00", "").strip()
                finally:
                    bitmap.close()
            finally:
                page.close()
