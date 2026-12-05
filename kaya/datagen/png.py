"""Render PDF pages to PNG with PyMuPDF (for image-input test documents)."""
from __future__ import annotations

from pathlib import Path

import pymupdf


def pdf_page_to_png(pdf_path: str | Path, page_no: int, out_path: str | Path, dpi: int = 150) -> Path:
    """Render 1-based page `page_no` of a PDF to a PNG file; returns the output path."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(str(pdf_path)) as doc:
        if not 1 <= page_no <= doc.page_count:
            raise ValueError(f"page {page_no} out of range 1..{doc.page_count}")
        doc[page_no - 1].get_pixmap(dpi=dpi).save(str(out))
    return out
