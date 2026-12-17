from io import BytesIO

import pytest
from pypdf import PdfWriter

from app.pdf_validation import InvalidPDF, UploadTooLarge, inspect_upload


def sample(encrypted=False, blank=False):
    doc = PdfWriter()
    if not blank:
        doc.add_blank_page(width=200, height=300)
    if encrypted:
        doc.encrypt("test")
    stream = BytesIO()
    doc.write(stream)
    return stream


def test_real_pdf():
    stream = sample()
    size = len(stream.getvalue())
    assert inspect_upload(stream, "Ders notları.PDF", size) == (size, 1)
    assert stream.tell() == 0


@pytest.mark.parametrize(
    "filename", ["../a.pdf", r"C:\files\a.pdf", "a.py", "a.pdf.exe", "a\n.pdf", ""]
)
def test_bad_name(filename):
    with pytest.raises(InvalidPDF):
        inspect_upload(sample(), filename, 4096)


@pytest.mark.parametrize("body", [b"", b"here", b"%PDF-1.4\ncorrupted"])
def test_corrupt(body):
    with pytest.raises(InvalidPDF):
        inspect_upload(BytesIO(body), "a.pdf", 4096)


def test_large():
    with pytest.raises(UploadTooLarge):
        inspect_upload(sample(), "a.pdf", 30)


def test_encrypted():
    with pytest.raises(InvalidPDF):
        inspect_upload(sample(encrypted=True), "a.pdf", 4096)


def test_empty():
    with pytest.raises(InvalidPDF):
        inspect_upload(sample(blank=True), "a.pdf", 4096)
