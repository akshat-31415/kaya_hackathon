"""Render simple synthetic PDFs with reportlab. Every page carries the synthetic-document footer.

Blocks: {"type": "heading", "text"}, {"type": "para", "text"}, {"type": "table", "rows": [[...], ...]},
{"type": "spacer", "height": 12}, {"type": "pagebreak"}.
"""
from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from kaya.datagen import FOOTER


def _footer(canvas, doc) -> None:  # noqa: ANN001 (reportlab callback)
    canvas.saveState()
    canvas.setFont("Helvetica", 7)
    canvas.drawString(doc.leftMargin, 0.4 * 72, f"{FOOTER} - page {doc.page}")
    canvas.restoreState()


def _flowables(title: str, blocks: list[dict]) -> list:
    styles = getSampleStyleSheet()
    out: list = [Paragraph(escape(title), styles["Title"])]
    for b in blocks:
        kind = b.get("type", "para")
        if kind == "heading":
            out.append(Paragraph(escape(str(b["text"])), styles["Heading2"]))
        elif kind == "para":
            out.append(Paragraph(escape(str(b["text"])), styles["BodyText"]))
        elif kind == "table":
            rows = [[Paragraph(escape("" if c is None else str(c)), styles["BodyText"]) for c in r] for r in b["rows"]]
            t = Table(rows, repeatRows=1 if b.get("header", True) else 0)
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            out.append(t)
        elif kind == "spacer":
            out.append(Spacer(1, b.get("height", 12)))
        elif kind == "pagebreak":
            out.append(PageBreak())
        else:
            raise ValueError(f"unknown block type {kind!r}")
    return out


def render_pdf(path: str | Path, title: str, blocks: list[dict]) -> Path:
    """Write a PDF with a title and the given blocks; returns the path."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(p), pagesize=letter, title=title, author="Kaya hackathon (synthetic)",
                            invariant=1)
    doc.build(_flowables(title, blocks), onFirstPage=_footer, onLaterPages=_footer)
    return p
