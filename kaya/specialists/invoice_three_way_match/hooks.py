"""Invoice three-way match (#28).

prepare (Python): ingest the invoice; an unreadable one goes to needs_review.
run (one LLM call): the model reads the invoice into lines, subtotal, charges and total with segment references.
    Python builds the quotes, checks every number against its quote, matches invoice lines to PO lines with #26's
    scorer, and computes every discrepancy itself: price, quantity against the receipt, unreceived lines, unknown
    lines, line extensions and the invoice total. approve is true only when there is none.
"""
from __future__ import annotations

import re

from pydantic import BaseModel, Field

from kaya.engine.context import Final, RunContext
from kaya.schemas import ItemRef
from kaya.specialists.invoice_three_way_match.models import Discrepancy, Input, Result
from kaya.specialists.item_record_linker import core as linker
from kaya.specialists.item_record_linker.models import ItemRecord
from kaya.specialists.quote_po_reconciler import extract

PRICE_TOL = 0.005
MONEY_TOL = 0.01


class AmountRef(BaseModel):
    """A printed amount with the segment that states it."""

    label: str | None = Field(default=None, description="Label as printed, e.g. Tax, Freight")
    value: float | None = Field(default=None)
    seg: int | None = Field(default=None)


class InvoiceExtraction(BaseModel):
    """The invoice read."""

    is_invoice: bool = Field(default=True, description="False when the document is not an invoice")
    po_reference: str | None = Field(default=None, description="The PO number printed on the invoice, if any")
    lines: list[extract.DocLine] = Field(default_factory=list)
    subtotal: AmountRef | None = None
    charges: list[AmountRef] = Field(default_factory=list, description="Tax, freight and other added charges")
    total: AmountRef | None = None


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """Ingest the invoice; needs_review when it cannot be read or the PO has no lines."""
    try:
        doc = ctx.ingest(inp.invoice_doc)
    except Exception as e:
        return Final(result=Result(approve=False), status="needs_review", reason=f"the invoice could not be read "
                     f"({type(e).__name__})", question="Please provide a readable invoice.")
    if not extract.segments(doc):
        return Final(result=Result(approve=False), status="needs_review", reason="the invoice has no readable text",
                     question="The invoice has no readable text; please provide a text or clean scan version.")
    if not inp.po.lines:
        return Final(result=Result(approve=False), status="needs_review", reason="the PO has no lines",
                     question="Please provide the PO lines to match the invoice against.")
    ctx.facts["_doc"] = doc
    return {}


def _norm_po(s: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def _fmt(v: float | None) -> str | None:
    if v is None:
        return None
    return f"{v:.2f}" if abs(v - round(v)) > 1e-9 else f"{v:g}"


def _amount(ctx: RunContext, segs, a: AmountRef | None):  # noqa: ANN001
    """(value, quote, locator) of a printed amount whose number appears in its segment, else None."""
    if a is None or a.value is None or a.seg is None or not 1 <= a.seg <= len(segs):
        return None
    s = segs[a.seg - 1]
    if not extract.in_text(a.value, s.text):
        ctx.warn(f"amount {a.value:g} is not in the cited text and was ignored")
        return None
    return a.value, s.text[:500], s.locator


def _match(inv_recs: list[linker.Rec], po_recs: list[linker.Rec]) -> dict[int, int]:
    cands = []
    for i, a in enumerate(inv_recs):
        for j, b in enumerate(po_recs):
            p = linker.score_pair(a, b)
            if p is not None and p.score >= linker.AMBIGUOUS_MIN:
                cands.append((p.score, i, j))
    out, used = {}, set()
    for _, i, j in sorted(cands, key=lambda c: -c[0]):
        if i not in out and j not in used:
            out[i] = j
            used.add(j)
    return out


def run(inp: Input, ctx: RunContext) -> Final:
    """Read the invoice, match it to the PO and the receipt, and list the discrepancies."""
    doc = ctx.facts.pop("_doc")
    segs = extract.segments(doc)
    po = inp.po
    po_table = "\n".join(f"line {l.line}: {l.description}" for l in po.lines)
    ex = extract.extract_document(ctx, [("INVOICE", doc)],
                                  f"Read the invoice. For reference only, PO {po.po_number} has these lines:\n"
                                  f"{po_table}\n(Report what the invoice says, not what the PO says.)",
                                  InvoiceExtraction, max_tokens=5000)
    if ex is None:
        return Final(result=Result(approve=False), status="needs_review",
                     reason="the model gave no usable reading of the invoice",
                     question="The invoice could not be read automatically; please review it manually.")
    if not ex.is_invoice or not ex.lines:
        return Final(result=Result(approve=False), status="needs_review", reason="no invoice lines were found",
                     question="Is this an invoice? Please check the document.")
    if ex.po_reference and _norm_po(po.po_number) not in _norm_po(ex.po_reference) and \
            _norm_po(ex.po_reference) not in _norm_po(po.po_number):
        return Final(result=Result(approve=False), status="needs_review",
                     reason=f"the invoice references PO {ex.po_reference}, not {po.po_number}",
                     question="Is this invoice for the PO given? The PO numbers differ.")
    recv: dict[str, float] = {}
    for r in inp.receipt.lines:
        recv[r.po_line] = recv.get(r.po_line, 0.0) + r.qty_received
    po_by_line = {l.line: l for l in po.lines}
    po_recs = [linker.prepare(ItemRecord(system="po", record_id=l.line, text=l.description,
                                         attributes=ItemRef(item_key=l.item_key, description=l.description)))
               for l in po.lines]
    lines = []  # (DocLine, quote, locator)
    for i, l in enumerate(ex.lines, 1):
        q = extract.quote_for(segs, l.seg_start, l.seg_end)
        if q is None or not extract.grounded_in(l, q[0]):
            ctx.warn(f"invoice line {l.line_label or i} is not supported by the document text and was ignored")
            continue
        for bad in extract.check_line(l, q[0]):
            ctx.warn(f"invoice line {l.line_label or i}: {bad} is not stated in the cited text and was ignored")
            setattr(l, bad, None)
        lines.append((l, q[0], q[1]))
    if not lines:
        return Final(result=Result(approve=False), status="needs_review", reason="no invoice line could be verified "
                     "against the document text", question="Please check the invoice manually.")
    inv_recs = [linker.prepare(ItemRecord(
        system="invoice", record_id=f"I{n}", text=f"{l.description or ''} {l.manufacturer or ''} {l.model or ''}".strip(),
        attributes=ItemRef(item_key=f"i{n}", description=l.description or "", manufacturer=l.manufacturer,
                           model=l.model))) for n, (l, _, _) in enumerate(lines)]
    match = _match(inv_recs, po_recs)
    if not match:
        return Final(result=Result(approve=False), status="needs_review", reason="no invoice line matches a PO line",
                     question="Is this invoice for the PO given?")
    found: list[tuple[Discrepancy, str, dict]] = []
    unchecked: list[str] = [f"invoice line {x.line_label or '?'} was ignored" for x in ex.lines if x not in
                            [l for l, _, _ in lines]]

    def add(kind, po_line, exp, got, note, quote, loc):  # noqa: ANN001
        found.append((Discrepancy(kind=kind, po_line=po_line, expected=exp, found=got, note=note), quote, loc))

    for n, (l, quote, loc) in enumerate(lines):
        label = l.line_label or str(n + 1)
        j = match.get(n)
        if j is None:
            add("unknown_line", None, None, _fmt(l.extended) or l.description,
                f"invoice line {label} does not match any PO line", quote, loc)
            continue
        pl = po.lines[j]
        if l.qty is None or l.unit_price is None:
            unchecked.append(f"quantity or price of invoice line {label} could not be read")
        got_recv = recv.get(pl.line)
        if not got_recv:
            add("unreceived_line", pl.line, "0" if got_recv is None else _fmt(got_recv), _fmt(l.qty),
                f"PO line {pl.line} was invoiced but no goods were received", quote, loc)
        elif l.qty is not None and l.qty > got_recv + 1e-9:
            add("qty_over_received", pl.line, _fmt(got_recv), _fmt(l.qty),
                f"invoiced {l.qty:g} but only {got_recv:g} received", quote, loc)
        if l.unit_price is not None and abs(l.unit_price - pl.unit_price) > PRICE_TOL:
            add("price_mismatch", pl.line, _fmt(pl.unit_price), _fmt(l.unit_price),
                f"invoice unit price differs from the PO price on line {pl.line}", quote, loc)
        if l.qty is not None and l.unit_price is not None and l.extended is not None:
            calc = round(l.qty * l.unit_price, 2)
            if abs(calc - l.extended) > max(MONEY_TOL, 0.0):
                add("extension_error", pl.line, _fmt(calc), _fmt(l.extended),
                    f"quantity times unit price is {calc:,.2f} but the line shows {l.extended:,.2f}", quote, loc)
    # total
    tot = _amount(ctx, segs, ex.total)
    sub = _amount(ctx, segs, ex.subtotal)
    ext_sum = round(sum(l.extended for l, _, _ in lines if l.extended is not None), 2)
    charges = [_amount(ctx, segs, c) for c in ex.charges]
    charge_sum = round(sum(c[0] for c in charges if c), 2)
    if sub and abs(sub[0] - ext_sum) > MONEY_TOL:
        add("total_error", None, _fmt(ext_sum), _fmt(sub[0]), "the subtotal differs from the sum of the line amounts",
            sub[1], sub[2])
    elif tot:
        expected_total = round((sub[0] if sub else ext_sum) + charge_sum, 2)
        if abs(tot[0] - expected_total) > MONEY_TOL:
            add("total_error", None, _fmt(expected_total), _fmt(tot[0]),
                "the invoice total differs from the sum of its lines and charges", tot[1], tot[2])
    if (ex.total and ex.total.value is not None and not tot) or (ex.subtotal and ex.subtotal.value is not None
                                                                  and not sub):
        unchecked.append("a printed total could not be verified")
    discrepancies, findings = [], []
    for d, quote, loc in found:
        eid = ctx.add_evidence(doc.source_id, quote, loc, doc.title)
        d.evidence_id = eid
        discrepancies.append(d)
        findings.append(ctx.finding(f"{d.kind}: {d.note} (expected {d.expected}, found {d.found})", [eid], 0.9,
                                    label=d.kind))
    if not discrepancies:
        l, quote, loc = lines[0]
        eid = ctx.add_evidence(doc.source_id, quote, loc, doc.title)
        findings.append(ctx.finding(f"All {len(match)} invoice line(s) agree with the PO and the receipt",
                                    [eid], 0.85, label="matched"))
    if unchecked and not discrepancies:
        return Final(result=Result(approve=False), findings=findings, status="needs_review",
                     reason="some checks could not run: " + "; ".join(unchecked),
                     question="Please check the invoice manually: " + "; ".join(unchecked) + ".")
    return Final(result=Result(discrepancies=discrepancies, approve=not discrepancies), findings=findings)


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """Drop discrepancies whose evidence did not verify; approve only when none remain and evidence verified."""
    res = final.result
    if not isinstance(res, Result):
        return final
    ok = ctx.verified_evidence_ids()
    keep = [d for d in res.discrepancies if d.evidence_id in ok]
    if len(keep) != len(res.discrepancies):
        ctx.warn(f"{len(res.discrepancies) - len(keep)} discrepancy(ies) dropped: their quote did not verify")
        res.approve = False  # never approve when something was found but could not be cited
        res.discrepancies = keep
    return final
