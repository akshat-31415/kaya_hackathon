"""Document ingestion: every input document becomes a list of addressable units with locators (plan.md 8 item 5).

- PDF: one unit per page (PyMuPDF text); tables on demand via pdfplumber (`page_tables`).
- CSV/XLSX: one unit per data row (1-based, header excluded), text "header: value | ...".
- HTML: visible text (BeautifulSoup); TXT/MD/JSON: plain text; both split into chunks with character offsets.
- PNG/JPG: an image unit (sent to the model as an image).
- UFGS SpecsIntact `.SEC` XML: one unit per numbered paragraph and list item (`section` locator, e.g. "2.2.1.a").
- UFGS spec PDFs: `spec_paragraphs()` splits the page text into the same numbered paragraphs, with pages.
`source_id = doc_<sha1(bytes)[:12]>`. Parsed documents are cached under $KAYA_HOME/.cache/ingest/.
Documents reach the model wrapped as <document source_id=".." title=".."><page n="3">...</page></document>, never
whole when large: `select_units()` keeps a table of contents plus the units that best match a query.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import math
import re
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable

from kaya.engine import config
from kaya.engine.cache import write_json_atomic
from kaya.schemas import DocumentRef, Locator

INGEST_VERSION = 5
CHUNK_CHARS = 3000
_REGISTRY: dict[str, "Document"] = {}


@dataclass
class Unit:
    """One addressable piece of a document: a page, a row, a spec paragraph or a text chunk."""

    locator: dict
    text: str
    label: str
    extra: dict = field(default_factory=dict)

    def loc(self) -> Locator:
        """The unit's locator as the shared Locator model."""
        return Locator(**self.locator)


@dataclass
class Document:
    """An ingested document."""

    source_id: str
    title: str
    path: str
    kind: str
    units: list[Unit]
    meta: dict = field(default_factory=dict)

    def full_text(self) -> str:
        """All unit texts joined."""
        return "\n".join(u.text for u in self.units)

    def find_units(self, locator: Locator | dict | None) -> list[Unit]:
        """Units addressed by a locator (page, row (+sheet), section prefix or char range)."""
        if locator is None:
            return []
        loc = locator if isinstance(locator, dict) else locator.model_dump(exclude_none=True)
        loc = {k: v for k, v in loc.items() if v is not None}
        out = []
        for u in self.units:
            ul = u.locator
            if "section" in loc and self.kind in ("sec", "specpdf") and "section" in ul:
                if _norm_ref(ul["section"]) == _norm_ref(loc["section"]):
                    out.append(u)
                continue
            if "page" in loc and ul.get("page") == loc["page"] and "row" not in ul:
                out.append(u)
            elif "row" in loc and ul.get("row") == loc["row"] and (not loc.get("sheet") or ul.get("sheet") == loc["sheet"]):
                out.append(u)
            elif "char_start" in loc and "char_start" in ul and ul["char_start"] <= loc["char_start"] < ul["char_end"]:
                out.append(u)
        if not out and "section" in loc and "page" in loc:
            out = [u for u in self.units if u.locator.get("page") == loc["page"]]
        return out


def _norm_ref(ref: str) -> str:
    ref = re.sub(r"^\s*(section\s+)?\d{2}\s\d{2}\s\d{2}(\.\d{2}\s\d{2})?\s*", "", str(ref), flags=re.I)
    return re.sub(r"[\s()]+", "", ref).strip(".").lower()


# ------------------------------------------------------------------ entry points

def resolve_path(ref: DocumentRef | dict | str | Path, base_dir: str | Path | None = None) -> Path:
    """Find the file a DocumentRef points at: relative to base_dir, then the cwd, then the repo root."""
    if isinstance(ref, dict):
        ref = DocumentRef(**ref)
    p = str(ref) if isinstance(ref, (str, Path)) else ref.path
    if not p:
        raise FileNotFoundError("document reference has no path")
    cand = Path(p).expanduser()
    tries = [cand] if cand.is_absolute() else [Path(base_dir or ".") / cand, Path.cwd() / cand, config.repo_root() / cand]
    for t in tries:
        if t.is_file():
            return t.resolve()
    raise FileNotFoundError(f"document not found: {p}")


def source_id_for(data: bytes) -> str:
    """doc_<sha1(bytes)[:12]>."""
    return "doc_" + hashlib.sha1(data).hexdigest()[:12]


def ingest(ref: DocumentRef | dict | str | Path, base_dir: str | Path | None = None) -> Document:
    """Ingest a document (cached by content hash). URL refs are fetched by webtools, not here."""
    if isinstance(ref, dict):
        ref = DocumentRef(**ref)
    if isinstance(ref, DocumentRef) and not ref.path and ref.source_id:
        if ref.source_id in _REGISTRY:
            return _REGISTRY[ref.source_id]
        cached = _load_cached(ref.source_id)
        if cached:
            return cached
        raise FileNotFoundError(f"unknown source_id {ref.source_id}; pass a path")
    path = resolve_path(ref, base_dir)
    data = path.read_bytes()
    sid = source_id_for(data)
    if sid in _REGISTRY:
        return _REGISTRY[sid]
    doc = _load_cached(sid)
    if doc is None:
        doc = _parse(path, data, sid)
        _save_cached(doc)
    title = (ref.title if isinstance(ref, DocumentRef) and ref.title else None) or doc.meta.get("section_title_full") or path.name
    doc.title = title
    _REGISTRY[sid] = doc
    return doc


def register(doc: Document) -> None:
    """Make a document (e.g. a fetched web page) resolvable by source_id in this process."""
    _REGISTRY[doc.source_id] = doc


def get_registered(source_id: str) -> Document | None:
    """A document ingested or registered earlier in this process."""
    return _REGISTRY.get(source_id)


def _cache_path(sid: str) -> Path:
    return config.cache_dir() / "ingest" / f"{sid}.json"


def _load_cached(sid: str) -> Document | None:
    p = _cache_path(sid)
    if not p.is_file():
        return None
    try:
        d = json.loads(p.read_text())
        if d.get("version") != INGEST_VERSION:
            return None
        return Document(source_id=d["source_id"], title=d["title"], path=d["path"], kind=d["kind"],
                        units=[Unit(**u) for u in d["units"]], meta=d.get("meta", {}))
    except (OSError, json.JSONDecodeError, KeyError, TypeError):
        return None


def _save_cached(doc: Document) -> None:
    if doc.kind == "image":
        return
    try:
        write_json_atomic(_cache_path(doc.source_id), {"version": INGEST_VERSION, **asdict(doc)})
    except OSError:
        pass


def _parse(path: Path, data: bytes, sid: str) -> Document:
    ext = path.suffix.lower()
    if ext == ".sec" or data[:200].lstrip().startswith(b"<?xml") and b"<SEC" in data[:2000]:
        return parse_sec(data, sid, str(path))
    if ext == ".pdf":
        return _parse_pdf(path, data, sid)
    if ext == ".csv":
        return _parse_csv(data, sid, str(path))
    if ext in (".xlsx", ".xlsm"):
        return _parse_xlsx(path, sid)
    if ext in (".png", ".jpg", ".jpeg", ".webp"):
        mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
        text = ocr_image(data, ext)
        if len(text.strip()) >= MIN_PAGE_CHARS:  # a scanned document: quotable OCR text, the image kept alongside
            u = Unit(locator={"page": 1}, text=text, label="page 1 (OCR)",
                     extra={"ocr": True, "image_b64": base64.b64encode(data).decode(), "mime": mime})
            return Document(sid, path.name, str(path), "scan", [u], meta={"pages": 1, "ocr": True})
        u = Unit(locator={"page": 1}, text="", label="image",
                 extra={"image_b64": base64.b64encode(data).decode(), "mime": mime})
        return Document(sid, path.name, str(path), "image", [u])
    text = data.decode("utf-8", errors="replace")
    if ext in (".html", ".htm"):
        return text_document(html_to_text(text), sid, path.name, str(path), kind="html")
    return text_document(text, sid, path.name, str(path), kind="text")


# ------------------------------------------------------------------ simple formats

def text_document(text: str, sid: str, title: str, path: str, kind: str = "text") -> Document:
    """A text document split into chunks of about CHUNK_CHARS characters on line boundaries."""
    units, start = [], 0
    while start < len(text):
        end = min(len(text), start + CHUNK_CHARS)
        if end < len(text):
            nl = text.rfind("\n", start + CHUNK_CHARS // 2, end)
            end = nl + 1 if nl > 0 else end
        units.append(Unit(locator={"char_start": start, "char_end": end}, text=text[start:end],
                          label=f"chars {start}-{end}"))
        start = end
    if not units:
        units = [Unit(locator={"char_start": 0, "char_end": 0}, text="", label="empty")]
    return Document(sid, title, path, kind, units)


def html_to_text(html: str) -> str:
    """Visible text of an HTML page."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript", "template"]):
        t.decompose()
    text = soup.get_text("\n")
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def _row_text(header: list[str], row: list) -> str:
    cells = []
    for i, v in enumerate(row):
        if v is None or str(v).strip() == "":
            continue
        h = header[i] if i < len(header) and header[i] else f"col{i + 1}"
        cells.append(f"{h}: {str(v).strip()}")
    return " | ".join(cells)


def _parse_csv(data: bytes, sid: str, path: str) -> Document:
    text = data.decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    header = [h.strip() for h in rows[0]] if rows else []
    units = [Unit(locator={"row": i}, text=_row_text(header, r), label=f"row {i}", extra={"cells": r})
             for i, r in enumerate(rows[1:], start=1) if any(c.strip() for c in r)]
    return Document(sid, Path(path).name, path, "csv", units, meta={"header": header})


def _parse_xlsx(path: Path, sid: str) -> Document:
    import openpyxl

    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    units = []
    headers = {}
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        hdr_idx = next((i for i, r in enumerate(rows) if sum(1 for c in r if c not in (None, "")) >= 2), None)
        if hdr_idx is None:
            continue
        header = [str(c).strip() if c is not None else "" for c in rows[hdr_idx]]
        headers[ws.title] = header
        for n, r in enumerate(rows[hdr_idx + 1:], start=1):
            if not any(c not in (None, "") for c in r):
                continue
            units.append(Unit(locator={"sheet": ws.title, "row": n}, text=_row_text(header, r),
                              label=f"{ws.title} row {n}", extra={"cells": [None if c is None else str(c) for c in r]}))
    return Document(sid, path.name, str(path), "xlsx", units, meta={"headers": headers})


# ------------------------------------------------------------------ OCR (scanned pages and images)

MIN_PAGE_CHARS = 25  # a PDF page with less extractable text than this is treated as scanned


def _tessdata() -> str | None:
    """Folder holding eng.traineddata (data/raw/ocr, a public Tesseract model; see data/raw/SOURCES.md)."""
    d = config.home() / "data" / "raw" / "ocr"
    return str(d) if (d / "eng.traineddata").is_file() else None


def _ocr_pdf_page(page) -> str:
    """Text of one PyMuPDF page via its built-in Tesseract OCR; '' when OCR is unavailable or fails."""
    td = _tessdata()
    if not td:
        return ""
    try:
        tp = page.get_textpage_ocr(tessdata=td, language="eng", dpi=300, full=True)
        return page.get_text("text", textpage=tp)
    except Exception:  # OCR is best effort: the page then stays text-less and specialists route it to review
        return ""


def ocr_image(data: bytes, ext: str = ".png") -> str:
    """OCR text of a PNG/JPG image ('' when OCR is unavailable)."""
    import pymupdf

    try:
        img = pymupdf.open(stream=data, filetype=ext.lstrip(".") or "png")
        page = pymupdf.open("pdf", img.convert_to_pdf())[0]
    except Exception:
        return ""
    return _ocr_pdf_page(page)


def _parse_pdf(path: Path, data: bytes, sid: str) -> Document:
    import pymupdf

    pdf = pymupdf.open(stream=data, filetype="pdf")
    units = []
    for i, p in enumerate(pdf):
        text = p.get_text("text")
        extra = {}
        if len(text.strip()) < MIN_PAGE_CHARS:
            ocr = _ocr_pdf_page(p)
            if len(ocr.strip()) >= MIN_PAGE_CHARS:
                text, extra = ocr, {"ocr": True}
        units.append(Unit(locator={"page": i + 1}, text=text, label=f"page {i + 1}" + (" (OCR)" if extra else ""),
                          extra=extra))
    doc = Document(sid, path.name, str(path), "pdf", units, meta={"pages": len(units)})
    paras = spec_paragraphs_from_pages([u.text for u in units])
    if paras["paragraphs"] and paras["section_number"]:
        doc.meta.update({k: paras[k] for k in ("section_number", "section_title")})
        doc.meta["spec_paragraphs"] = paras["paragraphs"]
    return doc


def page_tables(doc: Document, page: int) -> list[list[list[str]]]:
    """Tables on one PDF page (pdfplumber), as lists of rows of cell strings."""
    import pdfplumber

    with pdfplumber.open(doc.path) as pdf:
        if page < 1 or page > len(pdf.pages):
            return []
        return [[[c or "" for c in row] for row in t] for t in pdf.pages[page - 1].extract_tables()]


def page_image_b64(doc: Document, page: int, dpi: int = 150) -> str:
    """A PDF page rendered to PNG, base64-encoded (for scanned or graphical pages)."""
    import pymupdf

    pdf = pymupdf.open(doc.path)
    return base64.b64encode(pdf[page - 1].get_pixmap(dpi=dpi).tobytes("png")).decode()


# ------------------------------------------------------------------ UFGS .SEC XML

_SKIP_TEXT = {"NTE", "SPT", "OLG", "PRT", "HDR"}


def _inline_text(el: ET.Element, skip: set[str] = _SKIP_TEXT) -> str:
    parts = [el.text or ""]
    for ch in el:
        if ch.tag in skip:
            parts.append(ch.tail or "")
            continue
        if ch.tag in ("BRK", "BRL"):
            parts.append(" ")
        elif ch.tag in ("ITM", "LST", "REF"):
            parts.append("\n" + _inline_text(ch, skip) + "\n")
        elif ch.tag == "RTL":
            parts.append(" " + _inline_text(ch, skip))
        elif ch.tag in ("TAB",):
            parts.append("\n" + _table_text(ch) + "\n")
        else:
            parts.append(_inline_text(ch, skip))
        parts.append(ch.tail or "")
    return "".join(parts)


def _table_text(tab: ET.Element) -> str:
    rows = []
    for row in tab.iter("ROW"):
        cells = [_clean(" ".join(c.itertext())) for c in row.iter("CEL")]
        if any(cells):
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def _clean(text: str) -> str:
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def _clean_para(text: str) -> str:
    """Collapse whitespace into single spaces and drop bracket-only fragments left by optional text."""
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(?:(?<=\s)|^)[\[\]](?:\s*[\[\]])*(?=\s|$)", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _letter(n: int) -> str:
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(97 + r) + s
    return s


def parse_sec(data: bytes, sid: str, path: str) -> Document:
    """Parse a SpecsIntact .SEC file into numbered paragraph units (notes to the editor are skipped)."""
    text = data.decode("cp1252", errors="replace")
    text = re.sub(r"^<\?xml[^>]*\?>", "", text.lstrip())
    root = ET.fromstring(text)
    scn = root.find(".//SCN")
    stl = root.find(".//STL")
    number = re.sub(r"^\s*SECTION\s+", "", _clean(" ".join(scn.itertext())) if scn is not None else "", flags=re.I)
    title = _clean(" ".join(stl.itertext())) if stl is not None else ""
    paras: list[dict] = []
    for p_idx, prt in enumerate(root.iter("PRT"), start=1):
        ttl = prt.find("TTL")
        part_title = _clean(" ".join(ttl.itertext())) if ttl is not None else f"PART {p_idx}"
        _walk_spts(prt, str(p_idx), p_idx, paras)
        _ = part_title
    units = [Unit(locator={"section": p["ref"]}, text=p["text"], label=p["ref"],
                  extra={"part": p["part"], "title": p["title"], "kind": p["kind"]}) for p in paras]
    meta = {"section_number": number, "section_title": title, "section_title_full": f"UFGS {number} {title}".strip()}
    return Document(sid, meta["section_title_full"], path, "sec", units, meta=meta)


def _walk_spts(parent: ET.Element, prefix: str, part: int, out: list[dict]) -> None:
    n = 0
    for spt in _children_skipping_text(parent, "SPT"):
        n += 1
        ref = f"{prefix}.{n}"
        ttl = spt.find("TTL")
        title = _clean_para(_inline_text(ttl)) if ttl is not None else ""
        body = _clean_para(_inline_text(spt, _SKIP_TEXT | {"TTL"}))
        out.append({"ref": ref, "part": part, "title": title, "text": (title + ". " if title else "") + body,
                    "kind": "paragraph"})
        for olg in _children_skipping_text(spt, "OLG"):
            _walk_items(olg, ref, part, title, out)
        _walk_spts(spt, ref, part, out)


def _children_skipping_text(el: ET.Element, tag: str) -> Iterable[ET.Element]:
    """Direct children with this tag, also looking inside wrapper elements that are not structural (e.g. TXT)."""
    for ch in el:
        if ch.tag == tag:
            yield ch
        elif ch.tag not in _SKIP_TEXT and ch.tag not in ("TTL", "OLI") and len(ch):
            yield from (g for g in ch if g.tag == tag)


def _walk_items(olg: ET.Element, ref: str, part: int, title: str, out: list[dict]) -> None:
    counters = [0, 0, 0, 0]
    stack = ["", "", "", ""]
    for oli in olg.iter("OLI"):
        level = max(1, min(4, int(oli.get("LEVEL", "1") or 1)))
        counters[level - 1] += 1
        for k in range(level, 4):
            counters[k] = 0
        tok = _letter(counters[level - 1]) if level % 2 == 1 else str(counters[level - 1])
        stack[level - 1] = tok
        item_ref = ".".join([ref] + [stack[i] for i in range(level)])
        text = _clean_para(_inline_text(oli))
        out.append({"ref": item_ref, "part": part, "title": title, "text": text, "kind": "item"})


# ------------------------------------------------------------------ UFGS spec PDF text

_HEADER_RE = re.compile(r"^(SECTION\s+\d{2}\s\d{2}\s\d{2}(\.\d{2}\s\d{2})?\s+Page\s+\d+|UFGS-\d{2}\s\d{2}\s\d{2}.*\(\w+ \d{4}\)|"
                        r"USACE\s*/\s*NAVFAC.*|-- End of Section.*)$", re.I)
_PARA_RE = re.compile(r"^(\d\.\d{1,2}(?:\.\d{1,2}){0,4})\s{2,}(.*)$")
_ITEM_RE = re.compile(r"^([a-z]{1,2})\.\s{1,3}(.*)$")
_SUBITEM_RE = re.compile(r"^\((\d{1,2})\)\s+(.*)$")
_PART_RE = re.compile(r"^PART\s+(\d)\s+(.*)$")


def spec_paragraphs_from_pages(pages: list[str]) -> dict:
    """Split UFGS-style spec page text into numbered paragraphs and list items, with their pages.

    Returns {section_number, section_title, paragraphs: [{ref, part, title, text, page, kind}]}. Editor notes
    (between lines of asterisks) and page headers are dropped.
    """
    number = title = None
    paras: list[dict] = []
    cur: dict | None = None
    part = 0
    para_ref = None
    para_title = ""
    in_note = False
    sub_parent = None
    for pno, page in enumerate(pages, start=1):
        lines = page.splitlines()
        for i, raw in enumerate(lines):
            line = raw.strip()
            if not line:
                continue
            if re.fullmatch(r"\*{10,}", line.strip("[] ")):
                in_note = not in_note
                continue
            if in_note or _HEADER_RE.match(line):
                continue
            if number is None:
                m = re.match(r"^SECTION\s+(\d{2}\s\d{2}\s\d{2}(?:\.\d{2}\s\d{2})?)\s*$", line)
                if m:
                    number = m.group(1)
                    nxt = next((lines[j].strip() for j in range(i + 1, min(i + 4, len(lines))) if lines[j].strip()), "")
                    title = nxt or None
                    continue
            bare = line.lstrip("[] ")
            m = _PART_RE.match(bare)
            if m:
                part = int(m.group(1))
                cur = None
                continue
            m = _PARA_RE.match(bare)
            if m and part and m.group(1).startswith(f"{part}."):
                para_ref, para_title = m.group(1), m.group(2).strip()
                cur = {"ref": para_ref, "part": part, "title": para_title, "text": para_title + ".", "page": pno,
                       "kind": "paragraph"}
                paras.append(cur)
                sub_parent = None
                continue
            m = _ITEM_RE.match(bare)
            if m and para_ref and len(m.group(2)) > 1:
                sub_parent = f"{para_ref}.{m.group(1)}"
                cur = {"ref": sub_parent, "part": part, "title": para_title, "text": m.group(2), "page": pno, "kind": "item"}
                paras.append(cur)
                continue
            m = _SUBITEM_RE.match(bare)
            if m and sub_parent:
                cur = {"ref": f"{sub_parent}.{m.group(1)}", "part": part, "title": para_title, "text": m.group(2),
                       "page": pno, "kind": "item"}
                paras.append(cur)
                continue
            if cur is not None:
                cur["text"] += " " + line
    last: dict[str, dict] = {}
    for p in paras:  # a table of contents repeats refs with titles only: keep the last occurrence
        p["text"] = _clean_para(p["text"])
        last[p["ref"]] = p
    kept = [p for p in paras if last[p["ref"]] is p]
    return {"section_number": number, "section_title": title, "paragraphs": kept}


def spec_paragraphs(doc: Document) -> list[dict]:
    """Numbered spec paragraphs of a document: from .SEC units, or parsed from a UFGS-style PDF.

    Each item: {ref, part, title, text, kind, locator} where locator is a dict usable as an Evidence locator.
    """
    if doc.kind == "sec":
        return [{"ref": u.locator["section"], "part": u.extra.get("part"), "title": u.extra.get("title", ""),
                 "text": u.text, "kind": u.extra.get("kind", "paragraph"), "locator": dict(u.locator)} for u in doc.units]
    paras = doc.meta.get("spec_paragraphs") or []
    return [{**p, "locator": {"page": p["page"], "section": p["ref"]}} for p in paras]


# ------------------------------------------------------------------ rendering and retrieval

def estimate_tokens(text: str) -> int:
    """Token estimate: characters / 4."""
    return len(text) // 4


def _esc(s: str) -> str:
    return str(s).replace('"', "'")


def render_unit(doc: Document, u: Unit) -> str:
    """One unit wrapped in its tag (page, para, row or chunk)."""
    loc = u.locator
    if "section" in loc and doc.kind == "sec":
        return f'<para ref="{_esc(loc["section"])}">{u.text}</para>'
    if "row" in loc:
        sheet = f' sheet="{_esc(loc["sheet"])}"' if loc.get("sheet") else ""
        return f'<row n="{loc["row"]}"{sheet}>{u.text}</row>'
    if "page" in loc:
        return f'<page n="{loc["page"]}">{u.text}</page>'
    return f'<chunk start="{loc.get("char_start")}" end="{loc.get("char_end")}">{u.text}</chunk>'


def render_for_llm(doc: Document, units: list[Unit] | None = None, toc: bool = False) -> str:
    """The document (or the given units) wrapped in <document source_id title> tags for the prompt."""
    units = doc.units if units is None else units
    head = f'<document source_id="{doc.source_id}" title="{_esc(doc.title)}" kind="{doc.kind}">'
    body = "\n".join(render_unit(doc, u) for u in units)
    contents = ""
    if toc and len(units) < len(doc.units):
        contents = "<contents>" + "; ".join(u.label for u in doc.units[:400]) + "</contents>\n"
    return f"{head}\n{contents}{body}\n</document>"


_TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def bm25_rank(texts: list[str], query: str, k1: float = 1.5, b: float = 0.75) -> list[tuple[int, float]]:
    """Indices of texts ranked by BM25 score against the query (score > 0 only)."""
    docs = [_tokens(t) for t in texts]
    q = set(_tokens(query))
    if not docs or not q:
        return []
    avg = sum(len(d) for d in docs) / len(docs) or 1.0
    df = Counter(t for d in docs for t in set(d))
    n = len(docs)
    scores = []
    for i, d in enumerate(docs):
        tf = Counter(d)
        s = 0.0
        for t in q:
            if t not in tf:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avg))
        if s > 0:
            scores.append((i, s))
    return sorted(scores, key=lambda x: -x[1])


def select_units(doc: Document, query: str | None, budget_tokens: int) -> list[Unit]:
    """All units if they fit the budget; otherwise the best BM25 matches for the query, in document order."""
    total = sum(estimate_tokens(u.text) + 10 for u in doc.units)
    if total <= budget_tokens:
        return list(doc.units)
    ranked = [i for i, _ in bm25_rank([u.text for u in doc.units], query or "")] if query else []
    order = ranked + [i for i in range(len(doc.units)) if i not in set(ranked)]
    chosen, used = set(), 0
    for i in order:
        cost = estimate_tokens(doc.units[i].text) + 10
        if used + cost > budget_tokens:
            continue
        chosen.add(i)
        used += cost
    return [doc.units[i] for i in sorted(chosen)]


def search(docs: Iterable[Document], query: str, k: int = 8) -> list[dict]:
    """BM25 search across documents: [{source_id, label, locator, score, snippet}]."""
    pool = [(d, u) for d in docs for u in d.units if u.text]
    ranked = bm25_rank([u.text for _, u in pool], query)[:k]
    out = []
    for i, s in ranked:
        d, u = pool[i]
        out.append({"source_id": d.source_id, "title": d.title, "label": u.label, "locator": u.locator,
                    "score": round(s, 3), "snippet": u.text[:600]})
    return out
