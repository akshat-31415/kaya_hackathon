"""Delivery document matcher (#27).

prepare (Python): ingest the delivery document; a document with no readable text (an unreadable photo) goes to
    needs_review.
run (one LLM call): the model reads the delivery lines (label, description, model, quantity, segment); PNG scans also
    go to the model as an image. Python builds the quote, checks the quantity against it, scores every delivery line
    against every PO line with #26's logic and decides the status itself: match, qty_mismatch, model_mismatch,
    rating_mismatch or unknown_item.
"""
from __future__ import annotations

from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from kaya.engine import ingest
from kaya.engine.context import Final, RunContext
from kaya.schemas import ItemRef
from kaya.specialists.delivery_document_matcher.models import Input, MatchedLine, Result
from kaya.specialists.item_record_linker import core as linker
from kaya.specialists.item_record_linker.models import ItemRecord
from kaya.specialists.quote_po_reconciler import extract

MATCH_MIN = 0.5
TYPE_SIM_MIN = 0.55


class DeliveryExtraction(BaseModel):
    """The delivery document read."""

    is_delivery_document: bool = Field(default=True, description="False when it is not a delivery ticket or packing list")
    lines: list[extract.DocLine] = Field(default_factory=list)
    reference: str | None = Field(default=None, description="PO number printed on the document, if any")


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """Ingest the delivery document; needs_review when it has no readable text."""
    try:
        doc = ctx.ingest(inp.delivery_doc)
    except Exception as e:
        return Final(result=Result(), status="needs_review", reason=f"the delivery document could not be read "
                     f"({type(e).__name__})", question="Please provide a readable delivery ticket or packing list.")
    if not extract.segments(doc):
        return Final(result=Result(), status="needs_review", reason="the delivery document has no readable text "
                     "(an unreadable scan or photo)", question="The ticket could not be read; please type in or "
                     "re-scan the delivered lines.")
    if not any(len(po.lines) for po in inp.pos):
        return Final(result=Result(), status="needs_review", reason="no PO lines were given to match against",
                     question="Which purchase orders are open for this delivery?")
    ctx.facts["_doc"] = doc
    return {}


def _po_rec(po, line) -> linker.Rec:  # noqa: ANN001
    item = ItemRef(item_key=line.item_key, description=line.description)
    return linker.prepare(ItemRecord(system="po", record_id=f"{po.po_number}|{line.line}", text=line.description,
                                     attributes=item))


def _type_words(text: str) -> str:
    return " ".join(w for w in linker.norm_text(text).split() if not any(c.isdigit() for c in w))


def classify_line(d: linker.Rec, pos_recs: list[tuple]) -> tuple[str, tuple | None]:  # noqa: ANN001
    """(status without the quantity check, (po, line) key or None) for one delivery record against the PO lines."""
    best_ok = None
    best_conf = None
    for key, r, _ in pos_recs:
        p = linker.score_pair(d, r)
        if p is not None and p.score >= MATCH_MIN:
            if best_ok is None or p.score > best_ok[0]:
                best_ok = (p.score, key)
            continue
        reason = linker.hard_conflict(d, r)
        if reason:
            tsim = fuzz.token_sort_ratio(_type_words(d.text), _type_words(r.text)) / 100
            if tsim >= TYPE_SIM_MIN:
                kind = "model_mismatch" if reason.startswith("model") else "rating_mismatch"
                rank = (tsim, kind == "model_mismatch")
                if best_conf is None or rank > best_conf[0]:
                    best_conf = (rank, kind, key)
    if best_ok:
        return "match", best_ok[1]
    if best_conf:
        return best_conf[1], best_conf[2]
    return "unknown_item", None


def run(inp: Input, ctx: RunContext) -> Final:
    """Read the delivery lines and decide each status."""
    doc = ctx.facts.pop("_doc")
    segs = extract.segments(doc)
    images = [u.extra["image_b64"] for u in doc.units if u.extra.get("image_b64")][:1] if doc.kind == "scan" else None
    po_table = "\n".join(f"{po.po_number} line {l.line}: {l.description}; qty {l.qty:g}" for po in inp.pos
                         for l in po.lines)
    ex = extract.extract_document(ctx, [("DELIVERY DOCUMENT", doc)],
                                  "Read the delivery ticket or packing list into lines. For reference only, the open "
                                  f"PO lines are:\n{po_table}\n(Do not copy PO data into the lines: report what the "
                                  "delivery document says.)" + ("\nThe text segments are OCR and may contain "
                                                                 "errors; the page image is attached." if images else ""),
                                  DeliveryExtraction, max_tokens=5000, images=images)
    if ex is None:
        return Final(result=Result(), status="needs_review", reason="the model gave no usable reading of the document",
                     question="The delivery document could not be read automatically.")
    if not ex.is_delivery_document or not ex.lines:
        return Final(result=Result(), status="needs_review", reason="no delivery lines were found in the document",
                     question="Is this a delivery ticket or packing list? Please check the document.")
    pos_recs = [((po.po_number, l.line), _po_rec(po, l), l) for po in inp.pos for l in po.lines]
    qty_of = {k: l.qty for k, _, l in pos_recs}
    lines, findings = [], []
    for i, l in enumerate(ex.lines, 1):
        q = extract.quote_for(segs, l.seg_start, l.seg_end)
        label = (l.line_label or str(i)).strip()
        if q is None:
            ctx.warn(f"delivery line {label} had an invalid segment reference and was ignored")
            continue
        quote, loc = q
        if not extract.grounded_in(l, quote):
            ctx.warn(f"delivery line {label} is not supported by the document text and was ignored")
            continue
        if l.qty is not None and not extract.in_text(l.qty, quote):
            ctx.warn(f"delivery line {label}: quantity {l.qty:g} is not in the cited text; line left out")
            continue
        text = f"{l.description or ''} {l.manufacturer or ''} {l.model or ''}".strip() or quote
        item = ItemRef(item_key=f"d{i}", description=l.description or quote, manufacturer=l.manufacturer, model=l.model)
        rec = linker.prepare(ItemRecord(system="delivery", record_id=f"D{i}", text=text, attributes=item))
        status, key = classify_line(rec, pos_recs)
        if status == "match" and key and l.qty is not None and abs(l.qty - qty_of[key]) > 1e-9:
            status = "qty_mismatch"
        eid = ctx.add_evidence(doc.source_id, quote, loc, doc.title)
        lines.append(MatchedLine(doc_line=label, po_number=key[0] if key else None, po_line=key[1] if key else None,
                                 status=status, evidence_id=eid))
        ents = [x for x in (l.manufacturer, l.model) if x]
        where = f" to PO {key[0]} line {key[1]}" if key else ""
        extra = f" (delivered {l.qty:g}, ordered {qty_of[key]:g})" if status == "qty_mismatch" and key else ""
        findings.append(ctx.finding(f"Delivery line {label} is {status}{where}{extra}", [eid], 0.85, label=status,
                                    entities=ents))
    if not lines:
        return Final(result=Result(), status="needs_review", reason="no delivery line could be verified against the "
                     "document text", question="The delivered quantities could not be read reliably; please check.")
    return Final(result=Result(lines=lines), findings=findings)


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """Drop lines whose evidence did not verify."""
    res = final.result
    if not isinstance(res, Result) or not res.lines:
        return final
    ok = ctx.verified_evidence_ids()
    keep = [m for m in res.lines if m.evidence_id in ok]
    if len(keep) != len(res.lines):
        ctx.warn(f"{len(res.lines) - len(keep)} line(s) dropped: their quote did not verify")
        res.lines = keep
    return final
