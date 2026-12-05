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


def _submittals_unit(doc: ingest.Document) -> ingest.Unit | None:
    """The ingested unit of the Part 1 paragraph titled SUBMITTALS (its ref is the citable one)."""
    if doc.kind != "sec":
        return None
    return next((u for u in doc.units if u.extra.get("kind") == "paragraph" and u.extra.get("part") == 1
                 and (u.extra.get("title") or "").strip().upper() == "SUBMITTALS"), None)


def _add_item_listing(doc: ingest.Document, ref: str, raw: list[RawItem]) -> None:
    """Make the item list citable. The engine's paragraph text can omit items (the XML nests them where its reader
    does not look), so the parsed list, verbatim from the XML, is added to the in-memory document as one more unit at
    the SUBMITTALS paragraph's locator. Grounding then checks quotes against it like any other unit."""
    if doc.meta.get("register_listing") == ref:
        return
    lines, last = [], None
    for it in raw:
        if (it.sd_type, it.sd_title) != last:
            lines.append(f"{it.sd_type} {it.sd_title}")
            last = (it.sd_type, it.sd_title)
        lines.append(f"{it.description}; {it.classification}" if it.classification else it.description)
    doc.units.append(ingest.Unit(locator={"section": ref}, text="\n".join(lines), label=f"{ref} item list",
                                 extra={"part": 1, "title": "SUBMITTALS", "kind": "item"}))
    doc.meta["register_listing"] = ref


def _quote(item: RawItem, doc: ingest.Document, ref: str | None) -> tuple[str, Locator]:
    """The description as the quote, located at the SUBMITTALS paragraph (page too for PDFs)."""
    if doc.kind == "sec":
        return item.description, Locator(section=ref)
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
        unit = _submittals_unit(doc)
        sec_ref = unit.locator["section"] if unit is not None else (raw[0].paragraph_ref if doc.kind == "sec" else None)
        if doc.kind == "sec" and sec_ref:
            _add_item_listing(doc, sec_ref, raw)
        for it in raw:
            quote, loc = _quote(it, doc, sec_ref)
            ref_shown = sec_ref or it.paragraph_ref
            ev = ctx.add_evidence(doc.source_id, quote, loc, doc.title)
            item = SubmittalItem(item_id=f"SR-{len(submittals) + 1:03d}", spec_section=number,
                                 paragraph_ref=ref_shown, description=it.description, sd_type=it.sd_type,
                                 government_approval=it.government_approval, evidence_id=ev)
            submittals.append(item)
            g = " (Government approval)" if item.government_approval else ""
            findings.append(ctx.finding(f"{number} {ref_shown}: {it.sd_type} {it.description}{g}", [ev],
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


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """A register item whose quote does not verify keeps its parsed facts but loses its evidence id (and is warned)."""
    res = final.result
    if not isinstance(res, Result) or not res.submittals:
        return final
    ok = ctx.verified_evidence_ids()
    bad = [i for i in res.submittals if i.evidence_id and i.evidence_id not in ok]
    for item in bad:
        item.evidence_id = None
    if bad:
        ctx.warn(f"{len(bad)} register item(s) have no verified citation: " + ", ".join(i.item_id for i in bad[:10]))
        final.status = final.status or "needs_review"
        final.reason = final.reason or "some register items could not be cited verbatim"
        final.question = final.question or "Please check the register items that have no citation."
    return final
