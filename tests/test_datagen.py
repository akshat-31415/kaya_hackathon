"""Offline tests for kaya.datagen helpers."""
from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest
from openpyxl import load_workbook

from kaya.datagen import FOOTER, names
from kaya.datagen.pdf import render_pdf
from kaya.datagen.png import pdf_page_to_png
from kaya.datagen.xlsx import render_xlsx

NAMES = Path(__file__).parent / "fixtures" / "lookups" / "names_tiny.txt"


def test_names_load_and_pick():
    pool = names.load_names("dev", path=NAMES)
    assert pool == ["Alpha Testco", "Beta Testworks", "Gamma Fictive", "Delta Imaginal"]
    a = names.pick("dev", 2, seed=7, path=NAMES)
    assert a == names.pick("dev", 2, seed=7, path=NAMES) and len(set(a)) == 2
    with pytest.raises(ValueError):
        names.pick("dev", 10, seed=1, path=NAMES)
    with pytest.raises(ValueError):
        names.names_path("test")  # type: ignore[arg-type]


def test_names_missing(tmp_path):
    with pytest.raises(FileNotFoundError, match="WP-DATA"):
        names.load_names("dev", path=tmp_path / "none.txt")


def test_render_pdf_and_png(tmp_path):
    blocks = [{"type": "heading", "text": "Scope"}, {"type": "para", "text": "Rated output 1,250 kW & 480 V."},
              {"type": "table", "rows": [["Item", "Qty"], ["Panel <A>", 2]]}, {"type": "pagebreak"},
              {"type": "para", "text": "Second page text."}]
    pdf = render_pdf(tmp_path / "doc.pdf", "Test Quote", blocks)
    with pymupdf.open(str(pdf)) as d:
        assert d.page_count == 2
        texts = [p.get_text() for p in d]
    assert "Rated output 1,250 kW & 480 V." in texts[0] and "Panel <A>" in texts[0]
    assert all(FOOTER in t for t in texts)
    png = pdf_page_to_png(pdf, 1, tmp_path / "p1.png", dpi=50)
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    with pytest.raises(ValueError):
        pdf_page_to_png(pdf, 3, tmp_path / "p3.png")


def test_render_xlsx(tmp_path):
    p = render_xlsx(tmp_path / "b.xlsx", {"Bid": [["Line", "Price"], [1, 10.5]]})
    ws = load_workbook(p)["Bid"]
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0] == ("Line", "Price") and rows[1] == (1, 10.5) and rows[-1][0] == FOOTER
