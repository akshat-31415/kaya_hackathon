"""Negotiation brief (#20).

prepare (Python): turn the bid_leveling result into a citable text and per-bidder facts (rank, gap to the lowest leveled
total, plugs, exclusions and conditions, arithmetic findings); needs_review when there is nothing to compare.
run (LLM, one call, a few for many bidders): the model proposes asks and leverage points per bidder, citing fact ids.
postprocess (Python): every number must appear in the inputs or the facts (sentences that fail are removed); evidence
ids come from the cited facts (verbatim lines of the input); a bidder without any surviving ask or leverage point is
flagged.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from kaya.engine.context import Final, RunContext
from kaya.engine.grounding import normalize
from kaya.specialists.award_memo_writer.facts import FactBook
from kaya.specialists.award_memo_writer.numbers import allowed_numbers, derived_numbers, unsupported_numbers
from kaya.specialists.negotiation_brief.models import BidderBrief, Input, Result

MAX_BIDDERS_PER_CALL = 6


class PointDraft(BaseModel):
    """An ask or a leverage point."""

    text: str = Field(description="One sentence; every number copied from the facts")
    fact_ids: list[str] = Field(default_factory=list, description="Ids of the facts it rests on, e.g. K3")


class BidderDraft(BaseModel):
    """The model's brief for one bidder."""

    bidder: str = Field(description="Bidder name, copied exactly from the facts")
    asks: list[PointDraft] = Field(default_factory=list, description="What to ask this bidder for or to confirm")
    leverage_points: list[PointDraft] = Field(default_factory=list,
                                              description="Facts that strengthen the buyer's position with this bidder")


class BriefDraft(BaseModel):
    """Briefs for a group of bidders."""

    per_bidder: list[BidderDraft] = Field(default_factory=list)


TASK = (
    "Prepare negotiation points for each bidder listed in the facts above.\n"
    "- `asks`: concrete requests: confirm or price scope the bid excludes or leaves out (the adjustment amount is the "
    "price the buyer added to compare fairly), remove or clarify conditions, correct arithmetic errors, improve the "
    "price toward the lowest leveled total. 2 to 4 asks.\n"
    "- `leverage_points`: facts that give the buyer leverage with this bidder: a lower competing leveled total, the "
    "size of the gap, scope the bid left out, conditions the others did not set. 1 to 3 points.\n"
    "- Every number must be copied exactly from the facts; never calculate a number or name a bidder, item or price "
    "that is not in the facts. Cite the ids of the facts each sentence rests on. Do not make claims about quality or "
    "schedule.\n"
    "Return JSON: {\"per_bidder\": [{\"bidder\": ..., \"asks\": [{\"text\": ..., \"fact_ids\": [...]}], "
    "\"leverage_points\": [...]}]}."
)


def money(v: float | None) -> str:
    """12345.5 -> '12,345.50'."""
    return "n/a" if v is None else f"{v:,.2f}"


def build(inp: Input) -> tuple[FactBook, dict[str, list[str]]]:
    """Fact book and, per bidder, the ids of that bidder's facts (including shared comparison facts)."""
    r = inp.bid_leveling
    book = FactBook("bid_leveling result (input)")
    totals = {t.bidder: t.total for t in r.leveled_totals if t.total is not None}
    base = {t.bidder: t.total for t in r.base_totals}
    tot_line = {t.bidder: book.add_line(f"leveled_totals[{i}]", t.model_dump()) for i, t in enumerate(r.leveled_totals)}
    base_line = {t.bidder: book.add_line(f"base_totals[{i}]", t.model_dump()) for i, t in enumerate(r.base_totals)}
    ranking = sorted(totals, key=lambda b: (totals[b], b))
    lowest = ranking[0]
    per: dict[str, list[str]] = {b: [] for b in r.bidders}
    for rank, b in enumerate(ranking, start=1):
        lines = [tot_line[b]] + ([base_line[b]] if b in base_line else [])
        if b == lowest:
            per[b].append(book.add_fact(f"{b} has the lowest leveled total, {money(totals[b])} (rank {rank} of "
                                        f"{len(ranking)}).", lines))
        else:
            gap = totals[b] - totals[lowest]
            per[b].append(book.add_fact(
                f"{b} ranks {rank} of {len(ranking)} with a leveled total of {money(totals[b])}, which is "
                f"{money(gap)} above the lowest leveled total of {money(totals[lowest])} ({lowest}); computed difference.",
                lines + [tot_line[lowest]]))
        if b in base and base[b] is not None and base[b] != totals[b]:
            per[b].append(book.add_fact(f"{b}: base total {money(base[b])} before leveling, {money(totals[b])} after "
                                        f"adding {money(totals[b] - base[b])} of scope adjustments (computed).", lines))
    for b in r.bidders:
        if b not in totals:
            per[b].append(book.add_fact(f"{b} has no leveled total (its bid could not be priced).",
                                        [tot_line[b]] if b in tot_line else []))
    for i, a in enumerate(r.adjustments):
        ln = book.add_line(f"adjustments[{i}]", a.model_dump())
        per.setdefault(a.bidder, []).append(book.add_fact(
            f"{a.bidder} excluded, left out or only offered as an alternate item {a.item_key}; {money(a.amount)} was "
            f"added to compare fairly ({a.basis}).", [ln]))
    for i, ex in enumerate(r.exclusions):
        for j, it in enumerate(ex.items):
            ln = book.add_line(f"exclusions[{i}].items[{j}]", it.model_dump())
            if ex.bidder:
                per.setdefault(ex.bidder, []).append(book.add_fact(f"{ex.bidder} states ({it.type}): {it.text}", [ln]))
    for i, e in enumerate(r.math_errors):
        ln = book.add_line(f"math_errors[{i}]", e.model_dump())
        per.setdefault(e.bidder, []).append(book.add_fact(
            f"Arithmetic check on the bid of {e.bidder}: {e.kind} at line {e.line_no or 'total'}"
            + (f" (expected {money(e.expected)}, stated {money(e.found)})" if e.expected is not None and e.found is not None else "")
            + ".", [ln]))
    return book, per


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """Facts per bidder; needs_review when fewer than two bids have a leveled total."""
    r = inp.bid_leveling
    ranked = [t for t in r.leveled_totals if t.total is not None]
    if len(ranked) < 2:
        return Final(result=Result(per_bidder=[]), status="needs_review",
                     reason="fewer than two bids have a leveled total, so there is nothing to negotiate against",
                     question="The bid comparison is incomplete. Please supply the missing bids or a readable price "
                              "schedule and run the comparison again.")
    book, per = build(inp)
    book.register(ctx)
    ctx.facts["book"], ctx.facts["per"] = book, per
    return {}


def run(inp: Input, ctx: RunContext) -> Final:
    """The model proposes asks and leverage points per bidder (batched); Python checks them in postprocess."""
    book: FactBook = ctx.facts["book"]
    per: dict[str, list[str]] = ctx.facts["per"]
    names = [b for b in inp.bid_leveling.bidders if per.get(b)]
    drafts: list[BidderDraft] = []
    failed = 0
    for i in range(0, len(names), MAX_BIDDERS_PER_CALL):
        group = names[i:i + MAX_BIDDERS_PER_CALL]
        block = "\n".join(f"{fid}: {book.facts[fid].text}" for b in group for fid in per[b])
        user = f"<facts bidders=\"{'; '.join(group)}\">\n{block}\n</facts>\n\n{TASK}"
        resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}],
                       result_model=BriefDraft)
        if resp.parsed is None:
            failed += 1
            continue
        drafts += resp.parsed.per_bidder
    ctx.facts["drafts"] = drafts
    if failed:
        ctx.warn(f"{failed} group(s) of bidders returned no usable brief")
    return Final(result=Result(per_bidder=[]))


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """Number and citation checks; build the per-bidder briefs and findings."""
    if final.status is not None or "drafts" not in ctx.facts:
        return final
    book: FactBook = ctx.facts["book"]
    per: dict[str, list[str]] = ctx.facts["per"]
    allowed = (allowed_numbers(inp.model_dump(mode="json")) | allowed_numbers({"facts": book.facts_text()})
               | derived_numbers(inp.bid_leveling.model_dump(mode="json")))
    n = len(inp.bid_leveling.bidders)
    by_name = {normalize(b): b for b in inp.bid_leveling.bidders}
    briefs: dict[str, BidderBrief] = {}
    findings = []
    for d in ctx.facts["drafts"]:
        name = by_name.get(normalize(d.bidder))
        if name is None:
            ctx.warn(f"a brief for an unknown bidder {d.bidder!r} was removed")
            continue
        own = set(per.get(name, []))
        brief = briefs.setdefault(name, BidderBrief(bidder=name))
        for kind, pts in (("asks", d.asks), ("leverage_points", d.leverage_points)):
            for p in pts:
                bad = unsupported_numbers(p.text, allowed, n)
                if bad:
                    ctx.warn(f"{name}: a point was removed because it contained numbers not in the inputs: {bad}")
                    continue
                ids = [f for f in p.fact_ids if f in book.facts]
                ev = book.evidence_ids(ctx, ids or sorted(own)[:1])
                ok_now = ctx.verified_evidence_ids()
                ev = [e for e in ev if e in ok_now]
                if not ev:
                    ctx.warn(f"{name}: a point was removed because it cites no verifiable line of the input")
                    continue
                getattr(brief, kind).append(p.text.strip())
                for e in ev:
                    if e not in brief.evidence_ids:
                        brief.evidence_ids.append(e)
                findings.append(ctx.finding(f"{name}: {p.text}"[:300], ev, 0.8, label=kind[:-1] if kind == "asks"
                                            else "leverage", entities=[name]))
    ordered = [briefs[b] for b in inp.bid_leveling.bidders if b in briefs]
    res = Result(per_bidder=ordered)
    missing = [b for b in inp.bid_leveling.bidders if b not in briefs or not (briefs[b].asks and briefs[b].leverage_points)]
    if not ordered:
        return Final(result=res, status="needs_review", reason="no negotiation point survived the checks",
                     question="No verified points could be written; please review the comparison and retry.")
    if missing:
        return Final(result=res, findings=findings, status="needs_review",
                     reason="no verified asks or leverage points for: " + ", ".join(missing),
                     question="Some bidders have no usable negotiation points; please review them by hand.")
    return Final(result=res, findings=findings)
