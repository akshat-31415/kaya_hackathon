"""Bid math and anomaly checker (#17).

Python does everything that matters: the price tables are read with pdfplumber or openpyxl (`core.parse_bid_file`),
extensions, sums, unit mismatches, outliers and unbalanced prices are computed in `core`, and every error cites the
bid row it comes from. The model is used only when a bid has readable text but no price table that the parser can
read: it copies the price lines out as strings (with a verbatim quote per row), and Python parses and checks them.
A bid with no readable text (a scan, a blurred page) makes the run needs_review, with the errors found in the others.
"""
from __future__ import annotations

import re

from pydantic import BaseModel, Field

from kaya.engine import ingest
from kaya.engine.context import Final, RunContext
from kaya.engine.grounding import quote_matches
from kaya.specialists.award_memo_writer.facts import FactBook
from kaya.specialists.bid_exclusions_extractor.hooks import (bid_path, bidder_evidence, ingest_bid, input_budget,
                                                             is_readable, ocr_readable_pages)
from kaya.specialists.bid_math_checker import core
from kaya.specialists.bid_math_checker.models import Input, MathError, Result

MIN_PRICES_TO_COPY = 4  # fewer parseable prices than this (a garbled scan) is not worth a model copy-out
MAX_COPY_ROWS = 80  # beyond this many numeric lines the model is not asked to copy a table
ARITHMETIC = {"extension", "sum", "unit_mismatch"}


class RowDraft(BaseModel):
    """One price line copied from a bid by the model."""

    line_no: str | None = Field(default=None, description="Line or item number as printed")
    description: str = Field(description="Line description as printed")
    qty: str | None = Field(default=None, description="Quantity as printed, null if none")
    unit: str | None = Field(default=None, description="Unit as printed, null if none")
    unit_price: str | None = Field(default=None, description="Unit price as printed, null if none")
    extended: str | None = Field(default=None, description="Extended or line total as printed, null if none")
    quote: str = Field(description="The line of the bid, copied character for character")


class RowsExtraction(BaseModel):
    """Price lines found in one bid."""

    bidder: str | None = Field(default=None, description="Company submitting the bid, as written in it")
    lines: list[RowDraft] = Field(default_factory=list)
    stated_total: str | None = Field(default=None, description="The bid total as printed, null if none")
    total_quote: str | None = Field(default=None, description="The line that states the total, verbatim")


TASK = ("Copy every price line of the bid above into `lines`: line number, description, quantity, unit, unit price "
        "and extended price exactly as printed (strings; never compute or fix anything), with the line itself as "
        "`quote`. Give the stated bid total and the line that states it. Skip lines without a price. "
        "Return JSON: {\"bidder\": ..., \"lines\": [...], \"stated_total\": ..., \"total_quote\": ...}.")


def _from_input_lines(inp: Input, ctx: RunContext) -> list[tuple[ingest.Document | None, core.ParsedBid]]:
    """Lines given directly: they are written as a citable text (one line per BidLine) so errors can cite them."""
    if not inp.lines:
        return []
    book = FactBook("bid lines (input)")
    idx = [book.add_line(f"lines[{i}]", ln.model_dump()) for i, ln in enumerate(inp.lines)]
    book.register(ctx)
    by: dict[str, core.ParsedBid] = {}
    for ln, i in zip(inp.lines, idx):
        pb = by.setdefault(ln.bidder, core.ParsedBid(bidder=ln.bidder))
        pb.lines.append(core.LineRec(ln.bidder, str(ln.line_no), ln.description, ln.qty, ln.unit, ln.unit_price,
                                     ln.extended, locator=book.span(i), quote=book.lines[i]))
    return [(book.document, pb) for pb in by.values()]


def _llm_parse(doc: ingest.Document, ctx: RunContext) -> list[core.ParsedBid]:
    """Fallback: the model copies the price lines of a text bid; Python parses the numbers and locates the quotes."""
    if ingest.estimate_tokens(doc.full_text()) > input_budget():
        ctx.warn(f"{doc.title} is too long to copy price lines with the model in one call; not checked")
        return []
    user = f"{ingest.render_for_llm(doc)}\n\n{TASK}"
    resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}],
                   result_model=RowsExtraction)
    if resp.parsed is None:
        ctx.warn(f"the model returned no price lines for {doc.title}")
        return []
    bidder = resp.parsed.bidder or core.find_bidder(doc.full_text()) or doc.title
    pb = core.ParsedBid(bidder=bidder)
    for i, d in enumerate(resp.parsed.lines, start=1):
        unit = next((u for u in doc.units if quote_matches(d.quote, u.text)[0]), None)
        if unit is None:
            ctx.warn(f"dropped a price line whose quote was not found in {doc.title}")
            continue
        pb.lines.append(core.LineRec(bidder, (d.line_no or str(i)).strip(), d.description, core.parse_number(d.qty),
                                     d.unit, core.parse_number(d.unit_price), core.parse_number(d.extended),
                                     locator=dict(unit.locator), quote=d.quote))
    total = core.parse_number(resp.parsed.stated_total)
    tu = next((u for u in doc.units if resp.parsed.total_quote and quote_matches(resp.parsed.total_quote, u.text)[0]),
              None)
    if total is not None and tu is not None:
        pb.stated_total = core.TotalRec(total, dict(tu.locator), resp.parsed.total_quote or "")
    return [pb]


def collect(inp: Input, ctx: RunContext) -> tuple[list[tuple[ingest.Document | None, core.ParsedBid]], list[str]]:
    """Parse every bid. Returns ((document, parsed bid) pairs, titles of bids that cannot be read)."""
    pairs: list[tuple[ingest.Document | None, core.ParsedBid]] = _from_input_lines(inp, ctx)
    unreadable: list[str] = []
    for ref in inp.bids:
        doc = ingest_bid(ctx, ref)
        parsed = core.parse_bid_file(bid_path(ctx, ref), fallback_bidder=doc.title)
        good = [pb for pb in parsed if pb.lines]
        pairs += [(doc, pb) for pb in good]
        if len(good) == len(parsed):
            continue
        if any(w.startswith("wide table") for pb in parsed for w in pb.warnings):  # never guess the bidders
            unreadable.append(f"{doc.title} ({parsed[0].warnings[0]})")
            continue
        blank = [p for p in parsed[0].unreadable_pages if p not in ocr_readable_pages(doc)]  # OCR can read some
        many_rows = sum(1 for ln in doc.full_text().splitlines() if re.search(r"\d", ln)) > MAX_COPY_ROWS
        if many_rows and not good:
            ctx.warn(f"{doc.title}: a long price table with a layout the reader does not support (for example several "
                     "bidders side by side); it was not copied with the model")
        prices = len(re.findall(r"(?<![\w.])\d[\d,]*\.\d{2}\b", doc.full_text()))
        if not good and not blank and not many_rows and is_readable(doc) and prices >= MIN_PRICES_TO_COPY:  # no table the parser reads: the model copies
            llm = [pb for pb in _llm_parse(doc, ctx) if pb.lines]
            pairs += [(doc, pb) for pb in llm]
            if llm:
                continue
        unreadable.append(f"{doc.title} (pages without text: {blank})" if blank else doc.title)
    return pairs, unreadable


def to_math_errors(pairs: list[tuple[ingest.Document | None, core.ParsedBid]], errs: list[core.MathErr],
                   ctx: RunContext) -> tuple[list[MathError], list]:
    """MathError rows with evidence ids, and one finding per error."""
    docs = {pb.bidder: d for d, pb in pairs}
    out, findings = [], []
    for e in errs:
        doc = docs.get(e.bidder)
        ev = ctx.add_evidence(doc.source_id, e.quote, e.locator, doc.title) if doc and e.quote and e.locator else None
        out.append(MathError(bidder=e.bidder, line_no=e.line_no, kind=e.kind, expected=e.expected, found=e.found,
                             evidence_id=ev))
        ids = [i for i in (ev, bidder_evidence(ctx, doc, e.bidder) if doc else None) if i]
        where = f"line {e.line_no}" if e.line_no else "the bid total"
        detail = e.note or (f"expected {e.expected:,.2f}, stated {e.found:,.2f}" if e.expected is not None and
                            e.found is not None else "")
        findings.append(ctx.finding(f"{e.bidder}, {where}: {e.kind} ({detail}); computed in Python", ids,
                                    0.95 if e.kind in ARITHMETIC else 0.8, label=e.kind, entities=[e.bidder]))
    return out, findings


def run(inp: Input, ctx: RunContext) -> Final:
    """Parse, check in Python, cite; needs_review when a bid cannot be read."""
    if not inp.bids and not inp.lines:
        return Final(result=Result(), status="needs_review", reason="no bids or lines were given",
                     question="Which bid documents or lines should be checked?")
    pairs, unreadable = collect(inp, ctx)
    bids = [pb for _, pb in pairs if pb.lines]
    errs = core.check_bid_lines(bids)
    errors, findings = to_math_errors(pairs, errs, ctx)
    result = Result(errors=errors)
    if len(bids) == 1:
        ctx.warn("only one bid was readable: unit and outlier checks need at least two other bidders")
    if unreadable:
        return Final(result=result, findings=findings, status="needs_review",
                     reason="a bid has no readable price table: " + "; ".join(unreadable),
                     question="Please supply a readable copy of: " + "; ".join(unreadable)
                              + ". The errors listed are from the bids that could be read.")
    if not bids:
        return Final(result=result, status="needs_review", reason="no price lines could be read",
                     question="No price table could be read from the bids; please supply them in a readable form.")
    return Final(result=result, findings=findings, confidence=None if findings else 0.85)


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """An error whose cited row cannot be verified keeps its (Python-computed) numbers but loses the citation."""
    res = final.result
    if not isinstance(res, Result) or final.status == "failed":
        return final
    ok = ctx.verified_evidence_ids()
    bad = [e for e in res.errors if e.evidence_id and e.evidence_id not in ok]
    for e in bad:
        e.evidence_id = None
    if bad:
        ctx.warn(f"{len(bad)} error(s) lost their citation because the quoted row could not be verified")
    return final
