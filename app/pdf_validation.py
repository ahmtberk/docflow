"""Validate the uploaded stream before creating a document record."""

from pathlib import PurePosixPath
from typing import BinaryIO

from pypdf import PdfReader
from pypdf.errors import PyPdfError


class InvalidPDF(ValueError):
    pass


class UploadTooLarge(InvalidPDF):
    pass


def inspect_upload(stream: BinaryIO, filename: str, max_bytes: int) -> tuple[int, int]:
    if (
        not filename
        or len(filename) > 255
        or "/" in filename
        or "\\" in filename
        or any(ord(c) < 32 or ord(c) == 127 for c in filename)
        or PurePosixPath(filename).suffix.lower() != ".pdf"
    ):
        raise InvalidPDF("Invalid PDF filename")
    stream.seek(0, 2)
    size = stream.tell()
    stream.seek(0)
    if size > max_bytes:
        raise UploadTooLarge("File exceeds the upload limit")
    try:
        if stream.read(5) != b"%PDF-":
            raise InvalidPDF("Expected PDF content")
        stream.seek(0)
        reader = PdfReader(stream)
        if reader.is_encrypted:
            raise InvalidPDF("Encrypted PDFs are unsupported")
        pages = len(reader.pages)
        if pages == 0:
            raise InvalidPDF("PDF has no pages")
        return size, pages
    except InvalidPDF:
        raise
    except (
        PyPdfError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OverflowError,
        RecursionError,
    ) as exc:
        raise InvalidPDF("Unreadable PDF") from exc
    finally:
        stream.seek(0)
