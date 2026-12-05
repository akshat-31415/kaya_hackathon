"""Award memo writer (#19).

prepare (Python): turn the bid_leveling result into a citable text and a list of facts (ranking, margins, plugs, risks;
every amount formatted by Python); stop with needs_review when the upstream result has no decided recommendation.
run (LLM, one call): the model writes the memo and the reasons from the facts, citing fact ids.
postprocess (Python): the recommended bidder is the upstream recommendation, never the model's; every number in the
memo and the reasons must appear in the inputs or the facts (sentences that fail are removed); reasons and findings
carry verified evidence (verbatim lines of the input).
"""
from __future__ import annotations

import re

from pydantic import BaseModel, Field

from kaya.engine.context import Final, RunContext
from kaya.engine.grounding import normalize
from kaya.specialists.award_memo_writer.facts import FactBook
from kaya.specialists.award_memo_writer.models import Input, MemoReason, Result
from kaya.specialists.award_memo_writer.numbers import allowed_numbers, unsupported_numbers


class ReasonDraft(BaseModel):
    """One reason the model proposes."""

    text: str = Field(description="One or two sentences; every number copied from the facts")
    fact_ids: list[str] = Field(default_factory=list, description="Ids of the facts that support it, e.g. K2")


class MemoDraft(BaseModel):
    """The model's memo."""

    memo_markdown: str = Field(description="The memo in Markdown: a short summary, the basis of the recommendation, "
                               "scope adjustments, risks and next steps")
    reasons: list[ReasonDraft] = Field(default_factory=list)


TASK = (
    "Write the award memo for the recommended bidder from the facts above.\n"
    "- Markdown with a title and short sections: Recommendation, Basis (price after leveling), Scope adjustments, "
    "Risks, Next steps. Plain, specific sentences.\n"
    "- Every number (amounts, counts) must be copied exactly as it appears in the facts; never calculate or round a "
    "number, never write a number that is not in the facts. Do not write dates.\n"
    "- Name only the bidders and items that appear in the facts. Do not claim anything the facts do not state "
    "(no experience, quality or schedule claims).\n"
    "- `reasons`: 3 to 5 reasons for the recommendation, each citing the ids of the facts it rests on.\n"
    "Return JSON: {\"memo_markdown\": ..., \"reasons\": [{\"text\": ..., \"fact_ids\": [\"K1\"]}]}."
)


def money(v: float | None) -> str:
    """12345.5 -> '12,345.50'."""
    return "n/a" if v is None else f"{v:,.2f}"


def build_book(inp: Input) -> tuple[FactBook, str, list[str]]:
    """The fact book for a decided result. Returns (book, recommended bidder, ranking)."""
    r = inp.bid_leveling
    book = FactBook("bid_leveling result (input)")
    rec_line = book.add_line("recommendation", r.recommendation.model_dump())
    totals = {t.bidder: t.total for t in r.leveled_totals if t.total is not None}
    base = {t.bidder: t.total for t in r.base_totals}
    line_of = {}
    for i, t in enumerate(r.leveled_totals):
        line_of[t.bidder] = book.add_line(f"leveled_totals[{i}]", t.model_dump())
    base_line = {t.bidder: book.add_line(f"base_totals[{i}]", t.model_dump()) for i, t in enumerate(r.base_totals)}
    ranking = sorted(totals, key=lambda b: (totals[b], b))
    best = r.recommendation.bidder or ""
    for rank, b in enumerate(ranking, start=1):
        book.add_fact(f"{b} ranks {rank} of {len(ranking)} by leveled total: {money(totals[b])} "
                      f"(base total {money(base.get(b))}).", [line_of[b]] + ([base_line[b]] if b in base_line else []))
    if len(ranking) >= 2 and best in totals:
        other = next(b for b in ranking if b != best)
        gap = abs(totals[other] - totals[best])
        book.add_fact(f"The leveled total of {best} differs from {other} by {money(gap)} "
                      f"({'lower' if totals[best] <= totals[other] else 'higher'}); computed difference.",
                      [line_of[best], line_of[other]])
    desc = {}
    for row in r.matrix:
        desc[row.item_key] = row.item_key
    for i, a in enumerate(r.adjustments):
        ln = book.add_line(f"adjustments[{i}]", a.model_dump())
        if a.bidder == best:
            book.add_fact(f"Scope adjustment added to {best}: {money(a.amount)} for item {a.item_key} ({a.basis}).", [ln])
    for i, ex in enumerate(r.exclusions):
        for j, it in enumerate(ex.items):
            ln = book.add_line(f"exclusions[{i}].items[{j}]", it.model_dump())
            if ex.bidder == best:
                book.add_fact(f"{best} states ({it.type}): {it.text}", [ln])
    for i, e in enumerate(r.math_errors):
        ln = book.add_line(f"math_errors[{i}]", e.model_dump())
        if e.bidder == best:
            book.add_fact(f"Arithmetic check on the bid of {best}: {e.kind} at line {e.line_no or 'total'}.", [ln])
    for i, s in enumerate(r.recommendation.risks):
        book.add_fact(f"Risk noted in the comparison: {s}", [rec_line])
    for i, s in enumerate(r.recommendation.reasons):
        book.add_fact(f"Reason given in the comparison: {s}", [rec_line])
    return book, best, ranking


def prequal_paragraph(inp: Input) -> str:
    """A Python-written paragraph on the pre-qualification results (none, or their overall outcomes)."""
    if not inp.prequal:
        return ""
    overall = [p.overall for p in inp.prequal]
    flags = [f"{row.check} ({row.outcome})" for p in inp.prequal for row in p.scorecard if row.outcome != "pass"]
    text = f"Pre-qualification results supplied: {len(overall)}; overall outcomes: {', '.join(overall)}."
    if flags:
        text += " Checks not passed: " + ", ".join(flags) + "."
    return text


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """Build the facts; needs_review when the comparison reached no decision."""
    r = inp.bid_leveling
    ranked = [t for t in r.leveled_totals if t.total is not None]
    if not r.recommendation.bidder or len(ranked) < 2 or r.recommendation.bidder not in {t.bidder for t in ranked}:
        why = ("the comparison did not recommend a bidder" if not r.recommendation.bidder else
               "fewer than two bids have a leveled total" if len(ranked) < 2 else
               "the recommended bidder has no leveled total")
        risks = " ".join(r.recommendation.risks)
        return Final(result=Result(recommended_bidder=None, memo_markdown="", reasons=[]), status="needs_review",
                     reason=why + (f" ({risks})" if risks else ""),
                     question="The bid comparison is not decided. Please resolve it (for example supply a readable "
                              "bid) and run it again before an award memo is written.")
    book, best, ranking = build_book(inp)
    book.register(ctx)
    ctx.facts["book"] = book
    ctx.facts["best"] = best
    ctx.facts["ranking"] = ranking
    return {}


def run(inp: Input, ctx: RunContext) -> Final:
    """One call: the model writes the memo and the reasons; the rest is checked in postprocess."""
    book: FactBook = ctx.facts["book"]
    best: str = ctx.facts["best"]
    user = (f"<facts recommended_bidder=\"{best}\">\n{book.facts_text()}\n</facts>\n\n{TASK}")
    resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}],
                   result_model=MemoDraft)
    if resp.parsed is None:
        return Final(result=Result(recommended_bidder=best, memo_markdown="", reasons=[]), status="needs_review",
                     reason="the model returned no memo", question="The memo could not be written; please retry.")
    ctx.facts["draft"] = resp.parsed
    return Final(result=Result(recommended_bidder=best, memo_markdown=resp.parsed.memo_markdown, reasons=[]))


def _clean_lines(text: str, allowed: set[float], n_bidders: int, ctx: RunContext) -> str:
    keep, dropped = [], 0
    for line in text.splitlines():
        if unsupported_numbers(line, allowed, n_bidders):
            dropped += 1
            continue
        keep.append(line)
    if dropped:
        ctx.warn(f"{dropped} memo line(s) removed because they contained numbers not in the inputs")
    return "\n".join(keep)


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """Enforce the numbers rule, set the bidder from the input, attach cited reasons as findings."""
    if final.status is not None or "draft" not in ctx.facts:
        return final
    book: FactBook = ctx.facts["book"]
    best: str = ctx.facts["best"]
    draft: MemoDraft = ctx.facts["draft"]
    r = inp.bid_leveling
    allowed = allowed_numbers(inp.model_dump(mode="json")) | allowed_numbers({"facts": book.facts_text()})
    n = len(r.bidders)
    memo = _clean_lines(draft.memo_markdown, allowed, n, ctx)
    head = f"**Recommended bidder: {best}**"
    pre = prequal_paragraph(inp)
    if normalize(best) not in normalize(memo):
        memo = head + "\n\n" + memo
    if pre:
        memo += "\n\n" + pre
    reasons, findings = [], []
    for rd in draft.reasons:
        bad = unsupported_numbers(rd.text, allowed, n)
        if bad:
            ctx.warn(f"a reason was removed because it contained numbers not in the inputs: {bad}")
            continue
        ev = book.evidence_ids(ctx, rd.fact_ids)
        if not ev:
            ctx.warn("a reason was removed because it cites no known fact")
            continue
        f = ctx.finding(rd.text[:300], ev, 0.85, label="reason", entities=[best] if normalize(best) in normalize(rd.text) else [])
        findings.append(f)
        reasons.append(MemoReason(text=rd.text.strip(), source_finding_ids=[f.id]))
    res = Result(recommended_bidder=best, memo_markdown=memo.strip(), reasons=reasons)
    if not reasons:
        return Final(result=res, status="needs_review", reason="no reason survived the checks",
                     question="The memo has no verified reasons; please review the comparison and retry.")
    return Final(result=res, findings=findings)
