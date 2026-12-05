"""Submittal register builder (#2): fully deterministic.

The SUBMITTALS paragraph of a UFGS-style section lists items under "SD-nn Title" headings, with a "G" when the
Government approves. Python finds every item, its SD code and its G flag (`parse.py`), cites the item text in the
paragraph, and numbers the register. No model call is needed: descriptions are kept as written, which is also what
makes them verifiable. A document with no SUBMITTALS paragraph (not a spec section, or an unfamiliar format) is
reported as not found, never guessed.
"""
from __future__ import annotations

from pathlib import Path

from kaya.engine import ingest
from kaya.engine.context import Final, RunContext
from kaya.schemas import Locator
from kaya.specialists.submittal_register_builder.models import Input, Result, SubmittalItem
from kaya.specialists.submittal_register_builder.parse import RawItem, parse_pdf_pages, parse_sec_xml

CONFIDENCE = 0.95


def _read_items(doc: ingest.Document, path: str) -> tuple[str, list[RawItem]]:
    """(section number, raw items) for one ingested document."""
    number = str(doc.meta.get("section_number") or "")
    if doc.kind == "sec":
        data = Path(doc.path).read_bytes()
        num, items = parse_sec_xml(data)
        return num or number, items
    if doc.kind == "pdf":
        (items,) = parse_pdf_pages([u.text for u in doc.units])
        return number, items
    return number, []


def _quote(item: RawItem, doc: ingest.Document) -> tuple[str, Locator]:
    """A verbatim quote for the item and where it is: the description itself, in the SUBMITTALS paragraph."""
    if doc.kind == "sec":
        return item.description, Locator(section=item.paragraph_ref)
    return item.description, Locator(page=item.page, section=item.paragraph_ref)


def prepare(inp: Input, ctx: RunContext) -> Final:
    """Parse every spec document and build the register."""
    submittals: list[SubmittalItem] = []
    findings = []
    empty: list[str] = []
    for ref in inp.spec_docs:
        doc = ctx.ingest(ref)
        try:
            number, raw = _read_items(doc, ref.path or "")
        except Exception as e:  # unreadable or malformed XML: report, never guess
            ctx.warn(f"{doc.title}: could not parse ({type(e).__name__}); skipped")
            empty.append(doc.title)
            continue
        if not raw:
            empty.append(doc.title)
            continue
        for it in raw:
            quote, loc = _quote(it, doc)
            ev = ctx.add_evidence(doc.source_id, quote, loc, doc.title)
            item = SubmittalItem(item_id=f"SR-{len(submittals) + 1:03d}", spec_section=number,
                                 paragraph_ref=it.paragraph_ref, description=it.description, sd_type=it.sd_type,
                                 government_approval=it.government_approval, evidence_id=ev)
            submittals.append(item)
            g = " (Government approval)" if item.government_approval else ""
            findings.append(ctx.finding(f"{number} {it.paragraph_ref}: {it.sd_type} {it.description}{g}", [ev],
                                        CONFIDENCE, label=it.sd_type))
    result = Result(submittals=submittals)
    if not submittals:
        return Final(result=result, status="not_found",
                     reason="no SUBMITTALS paragraph with SD-coded items was found in the given document(s)",
                     question=None)
    if empty:
        return Final(result=result, findings=findings, status="needs_review",
                     reason=f"no submittal items were found in: {', '.join(empty)}",
                     question="Are these documents specification sections? Please check them manually.")
    return Final(result=result, findings=findings)
