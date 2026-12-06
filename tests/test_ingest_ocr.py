"""OCR fallback in ingest: scanned images and text-less PDF pages become quotable text."""
import io

import pytest

from kaya.engine import ingest


def _scan_png(text: str) -> bytes:
    import pymupdf
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.setFont("Helvetica", 12)
    c.drawString(72, 700, text)
    c.save()
    return pymupdf.open(stream=buf.getvalue(), filetype="pdf")[0].get_pixmap(dpi=150).tobytes("png")


needs_ocr = pytest.mark.skipif(ingest._tessdata() is None, reason="data/raw/ocr/eng.traineddata missing")


@needs_ocr
def test_png_scan_becomes_text(tmp_path):
    p = tmp_path / "scan.png"
    p.write_bytes(_scan_png("Delivery ticket: 12 units of breaker type QX-9 received."))
    doc = ingest.ingest(str(p))
    assert doc.kind == "scan"
    assert "breaker type" in doc.units[0].text
    assert doc.units[0].extra.get("ocr") is True


@needs_ocr
def test_image_only_pdf_page_is_ocred(tmp_path):
    import pymupdf

    img = pymupdf.open(stream=_scan_png("Payment terms are net 45 days from invoice."), filetype="png")
    p = tmp_path / "scanned.pdf"
    p.write_bytes(img.convert_to_pdf())
    doc = ingest.ingest(str(p))
    assert "net 45 days" in doc.units[0].text
    assert doc.units[0].extra.get("ocr") is True
