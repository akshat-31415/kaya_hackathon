"""Shared helpers for the WP-HO2 held-out builders (Tier 2 and Tier 3). Deterministic; no LLM calls."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import random
import re
import shutil
import warnings
from datetime import date, timedelta
from pathlib import Path

warnings.filterwarnings("ignore")
HOME = Path(os.environ.get("KAYA_HOME", "/home/atul-boyal/Projects/KayaAIHackathon/kaya_hackathon"))
HELD = HOME / "evals" / "heldout"
DATA = HOME / "data"
FOOTER = "Synthetic test document, Kaya hackathon"

ABBREV = {
    "spec_requirements_extractor": "sre", "submittal_register_builder": "srb", "procurement_log_builder": "plb",
    "sanctions_debarment_screen": "sds", "rfq_package_drafter": "rfq", "bid_exclusions_extractor": "bex",
    "bid_math_checker": "bmc", "commercial_terms_reviewer": "ctr", "submittal_review_drafter": "srd",
    "quote_po_reconciler": "qpr", "equipment_schedule_extractor": "ese", "certification_check": "cc",
    "country_of_origin_check": "coo", "bidder_question_responder": "bqr", "addenda_ack_checker": "aac",
    "award_memo_writer": "amw", "negotiation_brief": "nb", "delivery_document_matcher": "ddm",
    "invoice_three_way_match": "itm", "supplier_risk_monitor": "srm",
}


def names(kind: str = "company") -> list[str]:
    f = DATA / "processed" / ("fictional_names_heldout.txt" if kind == "company" else "fictional_people_heldout.txt")
    return [l.strip() for l in f.read_text().splitlines() if l.strip()]


def pick_names(seed: int, n: int, kind: str = "company") -> list[str]:
    rng = random.Random(seed)
    pool = names(kind)
    return rng.sample(pool, n)


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace(" ", " ")).strip().lower()


def make_item_key(category: str | None, rating: str | None, source_text: str | None) -> str:
    def slug(t):
        return re.sub(r"[^a-z0-9]+", "-", (t or "").lower()).strip("-")
    digest = hashlib.sha1((source_text or "").encode("utf-8")).hexdigest()[:6]
    return "-".join(p for p in [slug(category), slug(rating), digest] if p)


def iso(d: date) -> str:
    return d.isoformat()


# ---------------------------------------------------------------- case writing
def case_dir(spec: str, n: int) -> Path:
    return HELD / spec / f"{ABBREV[spec]}_ho_{n:03d}"


def write_case(spec: str, n: int, kind: str, inp: dict, key: dict, prov: dict, notes: str,
               files: dict[str, bytes | str] | None = None, copies: dict[str, Path] | None = None,
               eval_env: dict | None = None) -> Path:
    """Create the case dir (wiping any previous build) with docs, then case.json. `files` map rel path -> content."""
    d = case_dir(spec, n)
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    for rel, content in (files or {}).items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    for rel, src in (copies or {}).items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, p)
    key = dict(key)
    if "expected_status" not in key:
        raise ValueError("answer_key needs expected_status")
    case = {"case_id": d.name, "specialist": spec, "split": "heldout", "kind": kind, "trap": kind == "trap", "input": inp,
            "answer_key": key, "provenance": prov, "notes": notes}
    if eval_env:
        case["eval_env"] = eval_env
    (d / "case.json").write_text(json.dumps(case, indent=1, ensure_ascii=False))
    return d


def trap_status(*which: str) -> list[str]:
    return list(which) if which else ["needs_review", "not_found"]


# ---------------------------------------------------------------- PDF rendering (reportlab)
STYLES = {
    "sans": ("Helvetica", "Helvetica-Bold", 9.5, 54),
    "serif": ("Times-Roman", "Times-Bold", 10.5, 62),
    "mono": ("Courier", "Courier-Bold", 8.5, 48),
}


def pdf_bytes(blocks: list, style: str = "sans", title: str | None = None, landscape_page: bool = False,
              accent: str = "#1f3a5f", footer_extra: str | None = None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import LETTER, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, KeepTogether

    font, bold, size, margin = STYLES[style]
    buf = io.BytesIO()
    page = landscape(LETTER) if landscape_page else LETTER
    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=margin, rightMargin=margin, topMargin=margin,
                            bottomMargin=margin + 14, title=title or "document")
    base = ParagraphStyle("b", fontName=font, fontSize=size, leading=size * 1.35, spaceAfter=4)
    h1 = ParagraphStyle("h1", parent=base, fontName=bold, fontSize=size + 5, leading=size + 8, spaceAfter=6,
                        textColor=colors.HexColor(accent))
    h2 = ParagraphStyle("h2", parent=base, fontName=bold, fontSize=size + 1.5, spaceBefore=6, spaceAfter=3)
    cell = ParagraphStyle("c", parent=base, fontSize=size - 1, leading=(size - 1) * 1.25, spaceAfter=0)
    cellb = ParagraphStyle("cb", parent=cell, fontName=bold)
    avail = page[0] - 2 * margin
    story = []

    def esc(t):
        return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    for b in blocks:
        kind = b[0]
        if kind == "h1":
            story.append(Paragraph(esc(b[1]), h1))
        elif kind == "h2":
            story.append(Paragraph(esc(b[1]), h2))
        elif kind == "p":
            story.append(Paragraph(esc(b[1]), base))
        elif kind == "raw":
            story.append(Paragraph(b[1], base))
        elif kind == "space":
            story.append(Spacer(1, b[1]))
        elif kind == "bullets":
            for t in b[1]:
                story.append(Paragraph("&bull; " + esc(t), ParagraphStyle("bl", parent=base, leftIndent=14, firstLineIndent=-9)))
        elif kind == "numbered":
            for i, t in enumerate(b[1], 1):
                story.append(Paragraph(f"{b[2] if len(b) > 2 else ''}{i}. " + esc(t),
                                       ParagraphStyle("nl", parent=base, leftIndent=22, firstLineIndent=-18)))
        elif kind == "kv":
            rows = [[Paragraph(esc(k), cellb), Paragraph(esc(v), cell)] for k, v in b[1]]
            t = Table(rows, colWidths=[avail * 0.28, avail * 0.72])
            t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.grey)]))
            story.append(t)
            story.append(Spacer(1, 6))
        elif kind == "table":
            rows, widths = b[1], (b[2] if len(b) > 2 else None)
            hdr = b[3] if len(b) > 3 else True
            data = []
            for ri, r in enumerate(rows):
                data.append([Paragraph(esc(c), cellb if (hdr and ri == 0) else cell) for c in r])
            if widths:
                tot = sum(widths)
                cw = [avail * w / tot for w in widths]
            else:
                cw = None
            t = Table(data, colWidths=cw, repeatRows=1 if hdr else 0)
            ts = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                  ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
            if hdr:
                ts.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6ebf2")))
            t.setStyle(TableStyle(ts))
            story.append(t)
            story.append(Spacer(1, 6))
        elif kind == "pagebreak":
            from reportlab.platypus import PageBreak
            story.append(PageBreak())
        else:
            raise ValueError(kind)

    foot = FOOTER + (f" | {footer_extra}" if footer_extra else "")

    def on_page(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.grey)
        canvas.drawString(margin, 22, foot)
        canvas.drawRightString(page[0] - margin, 22, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()


def pdf_to_png(pdf: bytes, page_no: int = 0, zoom: float = 2.0, rotate_deg: float = 0.0, noise: bool = False,
               seed: int = 0) -> bytes:
    import fitz
    from PIL import Image, ImageFilter
    d = fitz.open(stream=pdf, filetype="pdf")
    pix = d[page_no].get_pixmap(matrix=fitz.Matrix(zoom, zoom))
    im = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")
    if rotate_deg:
        im = im.rotate(rotate_deg, expand=True, fillcolor=255, resample=Image.BICUBIC)
    if noise:
        rng = random.Random(seed)
        px = im.load()
        w, h = im.size
        for _ in range(w * h // 60):
            x, y = rng.randrange(w), rng.randrange(h)
            v = px[x, y]
            px[x, y] = max(0, min(255, v + rng.randint(-35, 20)))
        im = im.filter(ImageFilter.GaussianBlur(0.35))
    out = io.BytesIO()
    im.save(out, format="PNG")
    return out.getvalue()


def pdf_text(pdf: bytes) -> str:
    import fitz
    d = fitz.open(stream=pdf, filetype="pdf")
    return "\n".join(p.get_text() for p in d)


# ---------------------------------------------------------------- XLSX / CSV / text
def xlsx_bytes(sheets: dict[str, list[list]], widths: dict[str, list[int]] | None = None, footer: bool = True,
               bold_header: bool = True) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet()
        first = False
        ws.title = name[:31]
        for r in rows:
            ws.append(r)
        if bold_header and rows:
            for c in ws[1]:
                c.font = Font(bold=True)
                c.fill = PatternFill("solid", fgColor="E6EBF2")
        for i, w in enumerate((widths or {}).get(name, []), 1):
            ws.column_dimensions[chr(64 + i)].width = w
        if footer:
            ws.append([])
            ws.append([FOOTER])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def xlsx_text(b: bytes) -> str:
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(b), data_only=False)
    parts = []
    for ws in wb:
        for row in ws.iter_rows(values_only=True):
            parts.append(" | ".join("" if v is None else str(v) for v in row))
    return "\n".join(parts)


def csv_bytes(rows: list[list]) -> bytes:
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue().encode("utf-8")


def email_json(frm: str, to: str, subject: str, body: str, date_s: str, extra: dict | None = None) -> bytes:
    obj = {"from": frm, "to": to, "date": date_s, "subject": subject, "body": body + f"\n\n-- \n{FOOTER}"}
    if extra:
        obj.update(extra)
    return json.dumps(obj, indent=1).encode("utf-8")


def text_of(path: Path) -> str:
    """Text of a rendered document for the seeded-fact check."""
    suf = path.suffix.lower()
    if suf == ".pdf":
        return pdf_text(path.read_bytes())
    if suf == ".xlsx":
        return xlsx_text(path.read_bytes())
    if suf == ".png":
        side = path.parent.parent / "_render_text" / (path.name + ".txt")
        return side.read_text() if side.exists() else ""
    return path.read_text(errors="ignore")


def money(x: float) -> str:
    return f"{x:,.2f}"


def d_add(d: date, n: int) -> date:
    return d + timedelta(days=n)


def seeded(doc: str, *texts: str) -> list[dict]:
    return [{"doc": doc, "text": t} for t in texts]
