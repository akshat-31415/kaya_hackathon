"""Shared document-to-lines extraction for #23, #27 and #28.

A document is cut into numbered segments (a text line of a PDF or scan, or a whole spreadsheet row). The model reads
the numbered segments and reports each line item with the segment range it came from; Python builds the quote from
those segments (so it is verbatim by construction), checks that every reported number appears in that quote, and
keeps the locator. Nothing here does arithmetic beyond comparing numbers with tolerances.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import BaseModel, Field

from kaya.engine import ingest
from kaya.engine.context import RunContext
from kaya.engine.grounding import normalize
from kaya.specialists.expediting_tracker.core import date_in_quote, parse_date

MAX_SEGMENT_CHARS = 400
CALL_EFFORT = "low"  # reading, not reasoning; keeps slow reasoning models fast


@dataclass
class Seg:
    """One addressable piece of a document."""

    n: int
    text: str
    locator: dict


class DocLine(BaseModel):
    """One line item read from a document."""

    line_label: str | None = Field(default=None, description="Line number or item label as written")
    description: str | None = Field(default=None)
    manufacturer: str | None = Field(default=None)
    model: str | None = Field(default=None, description="Model or catalogue number as written")
    qty: float | None = Field(default=None)
    unit: str | None = Field(default=None, description="Unit of measure as written, e.g. ea")
    unit_price: float | None = Field(default=None)
    extended: float | None = Field(default=None, description="Line total as written")
    delivery_date: str | None = Field(default=None, description="Line delivery date as YYYY-MM-DD, if the line has one")
    seg_start: int = Field(description="First segment number of the line")
    seg_end: int | None = Field(default=None, description="Last segment number (same as seg_start for one segment)")


class DocTerm(BaseModel):
    """A document-level term such as payment terms, incoterms or an overall delivery date."""

    text: str | None = Field(default=None, description="Value as written (for delivery_date: YYYY-MM-DD)")
    seg: int | None = Field(default=None, description="Segment number that states it")


class DocExtraction(BaseModel):
    """Everything read from one document."""

    is_expected_type: bool = Field(default=True, description="False when the document is not what was asked for")
    lines: list[DocLine] = Field(default_factory=list)
    payment_terms: DocTerm | None = None
    incoterms: DocTerm | None = None
    delivery_date: DocTerm | None = None
    reference: str | None = Field(default=None, description="Document or PO/quote/invoice number if printed")
    vendor: str | None = Field(default=None, description="The supplier or vendor named in the document, as printed")


_CACHE: dict[str, list[Seg]] = {}


def _raw_lines(u: ingest.Unit) -> list[tuple[str, dict]]:
    return [(ln.strip()[:MAX_SEGMENT_CHARS], dict(u.locator)) for ln in u.text.splitlines() if ln.strip()]


def _pdf_page_lines(doc: ingest.Document, u: ingest.Unit) -> list[tuple[str, dict]]:
    """Visual lines of a PDF page with each table row as one line (pdfplumber); raw text lines when anything fails
    to verify against the page text, for scanned pages and when there is no table."""
    page_no = u.locator.get("page")
    if u.extra.get("ocr") or not page_no or not doc.path:
        return _raw_lines(u)
    try:
        import pdfplumber

        with pdfplumber.open(doc.path) as pdf:
            page = pdf.pages[page_no - 1]
            tables = page.find_tables()
            if not tables:
                return _raw_lines(u)
            items: list[tuple[float, str]] = []
            for t in tables:
                for row, cells in zip(t.rows, t.extract()):
                    text = " ".join(re.sub(r"\s+", " ", c or "").strip() for c in cells if c and c.strip())
                    if text:
                        items.append((row.bbox[1], text))

            def outside(o: dict) -> bool:
                return not any(tb.bbox[0] - 1 <= o.get("x0", 0) and o.get("x1", 0) <= tb.bbox[2] + 1
                               and tb.bbox[1] - 1 <= o.get("top", 0) and o.get("bottom", 0) <= tb.bbox[3] + 1
                               for tb in tables)

            for ln in page.filter(outside).extract_text_lines():
                if ln["text"].strip():
                    items.append((ln["top"], ln["text"].strip()))
        items.sort(key=lambda x: x[0])
        out = [(t[:MAX_SEGMENT_CHARS], dict(u.locator)) for _, t in items]
        if all(normalize(t) in normalize(u.text) for t, _ in out):
            return out
    except Exception:  # fall back to plain text lines
        pass
    return _raw_lines(u)


def segments(doc: ingest.Document) -> list[Seg]:
    """Numbered segments of a document, in reading order (cached per source id)."""
    if doc.source_id in _CACHE:
        return _CACHE[doc.source_id]
    out: list[Seg] = []
    for u in doc.units:
        if "row" in u.locator or doc.kind in ("csv", "xlsx"):
            if u.text.strip():
                out.append(Seg(len(out) + 1, u.text.strip()[:MAX_SEGMENT_CHARS * 2], dict(u.locator)))
            continue
        lines = _pdf_page_lines(doc, u) if doc.kind == "pdf" else _raw_lines(u)
        for text, loc in lines:
            out.append(Seg(len(out) + 1, text, loc))
    _CACHE[doc.source_id] = out
    return out


def render(doc: ingest.Document, segs: list[Seg], budget_chars: int = 40000) -> str:
    """The document as numbered segments for the prompt."""
    body, used = [], 0
    for s in segs:
        line = f"[{s.n}] {s.text}"
        used += len(line) + 1
        if used > budget_chars:
            body.append("[... document truncated ...]")
            break
        body.append(line)
    return f'<document source_id="{doc.source_id}" title="{doc.title}" kind="{doc.kind}">\n' + "\n".join(body) + \
        "\n</document>"


def quote_for(segs: list[Seg], start: int | None, end: int | None) -> tuple[str, dict] | None:
    """(quote, locator) for a segment range inside one locator unit, or None when the range is invalid."""
    if start is None or not 1 <= start <= len(segs):
        return None
    end = end if end is not None and start <= end <= len(segs) else start
    end = min(end, start + 8)
    chosen = [s for s in segs[start - 1:end] if s.locator == segs[start - 1].locator]
    return " ".join(s.text for s in chosen)[:500], segs[start - 1].locator


_NUM = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> list[float]:
    """All numbers in a text (thousands separators removed)."""
    out = []
    for m in _NUM.findall(text):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            continue
    return out


def in_text(value: float | None, quote: str, tol: float = 0.005) -> bool:
    """True when the value appears among the numbers of the quote."""
    if value is None:
        return False
    return any(abs(value - n) <= tol for n in numbers_in(quote))


def check_line(line: DocLine, quote: str) -> list[str]:
    """Names of the numeric fields that the quote does not contain (they must then be treated as unknown)."""
    bad = []
    for f in ("qty", "unit_price", "extended"):
        v = getattr(line, f)
        if v is not None and not in_text(v, quote):
            bad.append(f)
    return bad


def checked_date(iso: str | None, quote: str) -> str | None:
    """The ISO date when the quote states it, else None."""
    if iso and parse_date(iso) and date_in_quote(iso, quote):
        return parse_date(iso).isoformat()
    return None


def term_quote(segs: list[Seg], term: DocTerm | None) -> tuple[str, str, dict] | None:
    """(value, quote, locator) of a term whose text appears in its segment (else None)."""
    if term is None or not term.text or term.seg is None or not 1 <= term.seg <= len(segs):
        return None
    s = segs[term.seg - 1]
    if normalize(term.text) not in normalize(s.text):
        return None
    return term.text.strip(), s.text[:500], s.locator


def extract_document(ctx: RunContext, docs_and_labels: list[tuple[str, ingest.Document]], what: str,
                     result_model: type[BaseModel], max_tokens: int = 6000, images: list[str] | None = None,
                     extra_instructions: str = "") -> BaseModel | None:
    """One model call that reads the given documents (label, document) into `result_model` (parsed or None)."""
    parts = []
    for label, d in docs_and_labels:
        parts.append(f"=== {label} ===\n" + render(d, segments(d)))
    user = (f"{what}\n\n" + "\n\n".join(parts) + "\n\nReturn JSON for " + result_model.__name__ + ". Segment numbers "
            "are the numbers in square brackets of each document." + extra_instructions)
    content: str | list = user
    if images:
        content = [{"type": "text", "text": user}] + [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b}"}} for b in images]
    resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": content}],
                   result_model=result_model, max_tokens=max_tokens, effort=CALL_EFFORT)
    return resp.parsed


def grounded_in(line: DocLine, quote: str) -> bool:
    """True when the line's model number or most of its description words occur in the quote (rejects invented lines)."""
    nq = re.sub(r"[^a-z0-9]", "", quote.lower())
    if line.model and re.sub(r"[^a-z0-9]", "", line.model.lower()) and re.sub(r"[^a-z0-9]", "", line.model.lower()) in nq:
        return True
    words = [w for w in re.findall(r"[a-z0-9]+", (line.description or "").lower()) if len(w) >= 3]
    if not words:
        return False
    nqs = quote.lower()
    return sum(1 for w in words if w in nqs) / len(words) >= 0.6
