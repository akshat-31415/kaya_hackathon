"""Quote-to-PO reconciler (#23).

prepare (Python): ingest both documents.
run (one LLM call): the model reads both documents into lines and terms with segment references; Python builds the
    quotes from the segments, checks every number against its quote, matches lines with #26's scorer and compares
    every field itself.
Findings and mismatches cite the quote line and the PO line.
"""
from __future__ import annotations

import re

from pydantic import BaseModel
from rapidfuzz import fuzz

from kaya.engine.context import Final, RunContext
from kaya.specialists.quote_po_reconciler import core, extract
from kaya.specialists.quote_po_reconciler.models import Input, Mismatch, Result


class PairExtraction(BaseModel):
    """Both documents read."""

    quote: extract.DocExtraction
    po: extract.DocExtraction


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """Ingest both documents; needs_review when one cannot be read."""
    docs = {}
    for name, ref in (("quote", inp.quote_doc), ("po", inp.po_doc)):
        try:
            docs[name] = ctx.ingest(ref)
        except Exception as e:
            return Final(result=Result(), status="needs_review", reason=f"the {name} document could not be read "
                         f"({type(e).__name__})", question=f"Please provide a readable {name} document.")
        if not extract.segments(docs[name]):
            return Final(result=Result(), status="needs_review", reason=f"the {name} document has no readable text",
                         question=f"The {name} document has no text; please provide a text or clean scan version.")
    ctx.facts["_docs"] = docs
    return {}


def _lines(ctx: RunContext, ex: extract.DocExtraction, doc, segs, side: str) -> list[core.LineRec]:  # noqa: ANN001
    out = []
    for i, l in enumerate(ex.lines, 1):
        q = extract.quote_for(segs, l.seg_start, l.seg_end)
        if q is None:
            ctx.warn(f"a {side} line had an invalid segment reference and was ignored")
            continue
        quote, loc = q
        if l.model and re.sub(r"[^a-z0-9]", "", l.model.lower()) not in re.sub(r"[^a-z0-9]", "", quote.lower()):
            ctx.warn(f"{side} line {l.line_label or i}: model {l.model} is not in the cited text and was ignored")
            l.model = None
        for bad in extract.check_line(l, quote):
            ctx.warn(f"{side} line {l.line_label or i}: {bad} is not stated in the cited text and was ignored")
            setattr(l, bad, None)
        out.append(core.LineRec(i, l.line_label, (l.description or "").strip(), (l.model or None), l.qty, l.unit_price,
                                l.extended, extract.checked_date(l.delivery_date, quote), quote, loc,
                                maker=l.manufacturer))
    return out


def run(inp: Input, ctx: RunContext) -> Final:
    """Read both documents, match lines and report mismatches."""
    docs = ctx.facts.pop("_docs")
    dq, dp = docs["quote"], docs["po"]
    sq, sp = extract.segments(dq), extract.segments(dp)
    both = extract.extract_document(ctx, [("QUOTE", dq), ("PURCHASE ORDER", dp)],
                                    "Read the vendor quote and the purchase order into lines and terms.",
                                    PairExtraction)
    if both is None:
        return Final(result=Result(), status="needs_review", reason="the model gave no usable reading of the documents",
                     question="The documents could not be read automatically; please compare them manually.")
    if not both.quote.is_expected_type or not both.po.is_expected_type:
        return Final(result=Result(), status="needs_review", reason="one document is not a quote or not a purchase "
                     "order", question="Please provide the vendor quote and the PO issued against it.")
    ql, pl = _lines(ctx, both.quote, dq, sq, "quote"), _lines(ctx, both.po, dp, sp, "PO")
    pairs, uq, up = core.match_lines(ql, pl)
    if both.quote.vendor and both.po.vendor and fuzz.token_set_ratio(both.quote.vendor.lower(),
                                                                     both.po.vendor.lower()) < 70:
        return Final(result=Result(), status="needs_review", reason=f"the quote is from {both.quote.vendor} but the PO "
                     f"names {both.po.vendor}", question="Is this PO really issued against this quote?")
    if pairs and len(pairs) >= 2 and sum(1 for q, p in pairs if core.compare_model(q, p)) / len(pairs) > 0.5:
        return Final(result=Result(), status="needs_review", reason="most matched lines carry different model numbers, "
                     "so the documents probably describe different orders",
                     question="Do the quote and the PO belong together?")
    if not pairs:
        return Final(result=Result(), status="needs_review", reason="no line of the quote could be matched to a line "
                     "of the PO", question="Do these documents refer to the same order?")
    for l in uq:
        ctx.warn(f"quote line {l.key()} has no matching PO line")
    for l in up:
        ctx.warn(f"PO line {l.key()} has no matching quote line")
    mismatches, findings = [], []

    def add(field, qv, pv, keys, qq, ql_, pq, pl_):  # noqa: ANN001
        eq = ctx.add_evidence(dq.source_id, qq, ql_, dq.title)
        ep = ctx.add_evidence(dp.source_id, pq, pl_, dp.title)
        mismatches.append(Mismatch(field=field, quote_value=qv, po_value=pv, line_keys=keys, evidence_ids=[eq, ep]))
        where = f" on line {keys[0]}" if keys else ""
        ents = [x for x in (qv, pv) if field == "model" and x]
        findings.append(ctx.finding(f"{field} differs{where}: quote {qv}, PO {pv}", [eq, ep], 0.9, label=field,
                                    entities=ents))

    for q, p in pairs:
        for field, qv, pv in core.compare_pair(q, p):
            add(field, qv, pv, [p.key()], q.quote, q.locator, p.quote, p.locator)
    # document-level terms
    for field, same, a, b in (("payment_terms", core.same_payment, both.quote.payment_terms, both.po.payment_terms),
                              ("incoterms", core.same_incoterms, both.quote.incoterms, both.po.incoterms)):
        ta, tb = extract.term_quote(sq, a), extract.term_quote(sp, b)
        if ta and tb and not same(ta[0], tb[0]):
            add(field, ta[0], tb[0], [], ta[1], ta[2], tb[1], tb[2])
    if not any(l.delivery for l in ql + pl):
        ta, tb = extract.term_quote(sq, both.quote.delivery_date), extract.term_quote(sp, both.po.delivery_date)
        da = extract.checked_date(ta[0], ta[1]) if ta else None
        db = extract.checked_date(tb[0], tb[1]) if tb else None
        if da and db and da != db:
            add("delivery_date", da, db, [], ta[1], ta[2], tb[1], tb[2])
    if not mismatches:
        q, p = pairs[0]
        eq = ctx.add_evidence(dq.source_id, q.quote, q.locator, dq.title)
        ep = ctx.add_evidence(dp.source_id, p.quote, p.locator, dp.title)
        findings.append(ctx.finding(f"No mismatch found across {len(pairs)} matched line(s) and the stated terms",
                                    [eq, ep], 0.85, label="reconciled"))
    return Final(result=Result(mismatches=mismatches), findings=findings)


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """Drop mismatches whose quote or PO evidence did not verify."""
    res = final.result
    if not isinstance(res, Result) or not res.mismatches:
        return final
    ok = ctx.verified_evidence_ids()
    keep = [m for m in res.mismatches if all(e in ok for e in m.evidence_ids)]
    if len(keep) != len(res.mismatches):
        ctx.warn(f"{len(res.mismatches) - len(keep)} mismatch(es) dropped: evidence did not verify")
        res.mismatches = keep
    return final
