import sys
from io import BytesIO
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.pdf_validation import InvalidPDF, UploadTooLarge, inspect_upload
from app.processing import extract_pages


def text_pdf():
    """A native text PDF with a blank middle page to test page numbering."""
    writer = PdfWriter()
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    for label in ("First page", "", "Last page"):
        page = writer.add_blank_page(width=300, height=300)
        if not label:
            continue
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
        })
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 20 200 Td ({label}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    body = BytesIO()
    writer.write(body)
    return body.getvalue()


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


def test_ocr_image_only_page(tmp_path):
    if not (Path(sys.prefix) / "tessdata" / "tur.traineddata").exists():
        pytest.skip("Run python scripts/setup_ocr.py to install OCR models")
    # Rasterize the fixture so the test PDF contains no searchable text.
    path = tmp_path / "scan.pdf"
    with pdfium.PdfDocument(text_pdf()) as pdf:
        bitmap = pdf[0].render(scale=3)
        bitmap.to_pil().save(path, "PDF", resolution=216)
    [(text, is_ocr)] = extract_pages(path)
    assert is_ocr
    assert "first page" in text.lower()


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
