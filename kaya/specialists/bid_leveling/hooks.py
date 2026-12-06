"""Bid leveling (#15).

Python reads the price tables (core.parse_bid_file, shared with #17), checks the arithmetic, computes base totals,
plugs missing scope with the median of the other bidders, totals, ranks and picks the lowest leveled total. The model
(one call per group of bids, one for the narrative) only reads: it finds the exclusions and conditions in the bid
prose (#16's statement drafts, verified by #16's `assemble`), and for every scope item says whether the bid includes,
excludes, qualifies, offers as alternate or does not mention it, naming the price lines that carry the item. Prices come
only from those lines. A bid with an unreadable price table blocks the recommendation (needs_review).
"""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from statistics import median
from typing import Literal

from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from kaya.engine import ingest
from kaya.engine.context import Final, RunContext
from kaya.engine.grounding import normalize
from kaya.specialists.award_memo_writer.numbers import allowed_numbers, unsupported_numbers
from kaya.specialists.bid_exclusions_extractor.hooks import (Cand, Decision, StatementDraft, assemble, bidder_evidence,
                                                             candidates, drafts_from, ingest_bid, input_budget,
                                                             render_candidates, resolve_bidder)
from kaya.specialists.bid_exclusions_extractor.models import Result as ExclusionsResult
from kaya.specialists.bid_leveling.leveling import PRICED_STATUSES, CellIn, level
from kaya.specialists.bid_leveling.models import (Adjustment, BidderTotal, Cell, Input, MatrixRow, Recommendation,
                                                  Result)
from kaya.specialists.bid_math_checker import core
from kaya.specialists.bid_math_checker import hooks as math_hooks
from kaya.specialists.bid_math_checker.models import Input as MathInput

Status = Literal["included", "excluded", "not_mentioned", "alternate", "qualified"]


class CellDraft(BaseModel):
    """The model's reading of one scope item in one bid."""

    item_key: str = Field(description="Scope item key, copied exactly")
    status: Status = Field(description="included: priced in a line; excluded: stated as not included or by others; "
                           "not_mentioned: neither priced nor mentioned; alternate: offered only as an alternate or "
                           "separate option; qualified: priced but with a condition on the price")
    line_nos: list[str] = Field(default_factory=list, description="Price line numbers that carry this item (as given "
                                "in <price_lines>); empty if none")
    statement_idx: int | None = Field(default=None, description="Number of the candidate sentence (from this bid's "
                                      "<candidates>) that makes the item excluded, alternate or qualified; null "
                                      "otherwise")


class BidDraft(BaseModel):
    """The model's reading of one bid."""

    source_id: str = Field(description="source_id of the bid document, copied from the <document> tag")
    bidder: str | None = Field(default=None, description="Company submitting the bid, as written in it")
    decisions: list[Decision] = Field(default_factory=list, description="One entry per numbered candidate sentence of "
                                      "this bid")
    extra: list[StatementDraft] = Field(default_factory=list, description="Statements of the bid that are not among "
                                        "its candidates, each quoted as one sentence")
    cells: list[CellDraft] = Field(default_factory=list, description="One entry per scope item")


class BatchDraft(BaseModel):
    """Readings of a group of bids."""

    bids: list[BidDraft] = Field(default_factory=list)


class Point(BaseModel):
    """A reason or a risk with the evidence ids it rests on."""

    text: str = Field(description="One or two sentences; every number must be copied from the facts")
    evidence_ids: list[str] = Field(default_factory=list, description="Evidence ids from the catalog")


class Narrative(BaseModel):
    """Reasons for and risks of the recommendation."""

    reasons: list[Point] = Field(default_factory=list)
    risks: list[Point] = Field(default_factory=list)


MAP_TASK = (
    "For every bid above (each <bidder_lines> block), return:\n"
    "1. `decisions`: for each numbered candidate sentence of that bid (a program pre-selected them by keywords): "
    "`keep` true only when it really excludes, conditions or qualifies the scope or price, or is an assumption, "
    "clarification, alternate offer or the validity period; its `type` and what it `affects`. Greetings, promises and "
    "confirmations that the bid responds to the request are keep=false. `extra`: statements of the bid that are not "
    "candidates, each one sentence copied character for character.\n"
    "2. `cells`: exactly one entry for each scope item below, with its `item_key` copied exactly. Judge by meaning, "
    "not by wording: a line called 'Winding temperature relay panel' can carry the scope item 'Temperature "
    "monitoring'. Set `line_nos` to the price lines of that bid that carry the item (the numbers shown in "
    "<price_lines>; <suggested_matches> is only a guess); a priced line can carry only one item. Status rules: "
    "included = a priced line carries it; excluded = the bid says it is not included, left out or by others (or the "
    "schedule marks it excluded) (give `statement_idx`, the candidate number, when a sentence says so); not_mentioned "
    "= no priced line and no sentence about it; alternate = offered only as an alternate or separate option (give "
    "`statement_idx`); qualified = priced, but a sentence puts a condition on that price (give `statement_idx`).\n"
    "Give one entry per <bidder_lines> block, copying its `source_id` and bidder name. Return JSON: {\"bids\": "
    "[{\"source_id\": ..., \"bidder\": ..., \"decisions\": [...], \"extra\": [...], \"cells\": [...]}]}."
)

NARRATIVE_TASK = (
    "Write the reasons for the recommendation and the risks, from the facts above only.\n"
    "- 2 to 4 reasons and 2 to 4 risks, one or two sentences each. Every number you write must be copied exactly from "
    "the facts (amounts as formatted there); never calculate a new number.\n"
    "- Cite evidence: `evidence_ids` are ids from the catalog that support the sentence.\n"
    "- Name only bidders and items that appear in the facts. Return JSON: {\"reasons\": [...], \"risks\": [...]}."
)


@dataclass
class BidState:
    """Everything known about one bidder while the run proceeds."""

    doc: ingest.Document | None
    parsed: core.ParsedBid
    readable: bool = True
    cands: list[Cand] = field(default_factory=list)      # candidate sentences of the bid
    statements: list = field(default_factory=list)       # ExclusionItem
    cells: dict[str, tuple[str, list[core.LineRec], int | None]] = field(default_factory=dict)  # item -> status, lines, item idx


def money(v: float | None) -> str:
    """12345.5 -> '12,345.50'."""
    return "n/a" if v is None else f"{v:,.2f}"


def _lines_view(pb: core.ParsedBid) -> str:
    rows = []
    for ln in pb.lines:
        amt = ln.amount if ln.amount is not None else (ln.price_text or "no price")
        rows.append(f"{ln.line_no} | {ln.description} | qty {ln.qty if ln.qty is not None else '-'} | "
                    f"{ln.unit or '-'} | {money(amt) if isinstance(amt, float) else amt}")
    return "<price_lines>\n" + "\n".join(rows) + "\n</price_lines>"


def _scope_view(inp: Input) -> str:
    rows = []
    for x in inp.package.scope_items:
        extra = [f"qty {x.qty:g}" if x.qty is not None else "", f"rating {x.rating_value:g} {x.rating_unit or ''}".strip()
                 if x.rating_value is not None else "", f"tag {x.tag}" if x.tag else "",
                 f"model {x.model}" if x.model else ""]
        rows.append(f"- item_key={x.item_key} | {x.description}" + "".join(f" | {e}" for e in extra if e))
    return f"<scope package=\"{inp.package.name}\">\n" + "\n".join(rows) + "\n</scope>"


MAX_BIDS_PER_CALL = 2   # a long answer for many bids is where a slow reasoning model loses bids
PARALLEL_CALLS = 3
SUGGEST_MIN = 55
RESCUE_MIN = 62     # an unclaimed priced line this similar to an item the model called not_mentioned is that item
GLOBAL_MIN = 45     # second pass, also needs a price in line with the other bidders' prices for the item


def suggest_matches(inp: Input, pb: core.ParsedBid) -> dict[str, tuple[str, int]]:
    """Python's own guess of which price line carries which scope item: greedy best description similarity,
    one line per item and one item per line, above SUGGEST_MIN. Returns item_key -> (line_no, score)."""
    pairs = []
    for item in inp.package.scope_items:
        for ln in pb.lines:
            if ln.is_alternate:
                continue
            score = int(fuzz.token_set_ratio(normalize(item.description), normalize(ln.description)))
            if score >= SUGGEST_MIN:
                pairs.append((score, item.item_key, ln.line_no))
    out: dict[str, tuple[str, int]] = {}
    used: set[str] = set()
    for score, key, no in sorted(pairs, key=lambda t: (-t[0], t[1], t[2])):
        if key not in out and no not in used:
            out[key] = (no, score)
            used.add(no)
    return out


def _bid_block(st: BidState, hints: dict[str, tuple[str, int]] | None = None) -> str:
    """The prompt block of one bid: its price lines, the program's line guesses and the candidate sentences. The whole
    letter is not sent: the candidates are every sentence with a cue word, which keeps the call short."""
    doc = st.doc
    assert doc is not None
    lines = _lines_view(st.parsed) if st.parsed.lines else "(the price lines of this bid could not be read)"
    hint = ""
    if hints:
        hint = ("\n<suggested_matches note=\"a program's guess from description similarity; may be wrong\">\n"
                + "\n".join(f"{k} -> line {no} (similarity {sc})" for k, (no, sc) in hints.items())
                + "\n</suggested_matches>")
    cands = f"\n{render_candidates(st.cands)}" if st.cands else "\n<candidates>\n(none)\n</candidates>"
    return (f"<bidder_lines bidder=\"{st.parsed.bidder}\" source_id=\"{doc.source_id}\" title=\"{doc.title}\">\n"
            f"{lines}{hint}{cands}\n</bidder_lines>")


def _groups(states: list[BidState], budget: int, inp: Input, max_bids: int) -> list[list[BidState]]:
    """Bids grouped for the model: at most `max_bids` per call and within the token budget."""
    out, cur, used = [], [], 0
    for st in states:
        cost = ingest.estimate_tokens(_bid_block(st, suggest_matches(inp, st.parsed))) + 50
        if cur and (used + cost > budget or len(cur) >= max_bids):
            out.append(cur)
            cur, used = [], 0
        cur.append(st)
        used += cost
    if cur:
        out.append(cur)
    return out


def _apply_draft(inp: Input, st: BidState, draft: BidDraft, scope_keys: list[str], ctx: RunContext) -> list:
    """Verify the statements, reconcile the cells with the price lines; returns findings."""
    assert st.doc is not None
    drafts, pos = drafts_from(st.cands, draft.decisions, draft.extra)
    items, findings, index_of = assemble(st.doc, drafts, ctx)
    st.statements = items
    by_no: dict[str, core.LineRec] = {}
    for ln in st.parsed.lines:
        by_no.setdefault(ln.line_no, ln)
    desc = {x.item_key: x.description for x in inp.package.scope_items}
    claims: dict[str, list[str]] = {}
    for c in draft.cells:
        if c.item_key in desc:
            for no in c.line_nos:
                if str(no).strip() in by_no and c.item_key not in claims.setdefault(str(no).strip(), []):
                    claims[str(no).strip()].append(c.item_key)
    owner: dict[str, str] = {}
    for no, keys in claims.items():  # a price line carries one item: the most similar item description wins
        owner[no] = max(keys, key=lambda k: fuzz.token_set_ratio(normalize(desc[k]), normalize(by_no[no].description)))
        if len(keys) > 1:
            ctx.warn(f"{st.parsed.bidder}: line {no} was mapped to {len(keys)} scope items; kept for the closest")
    hints = suggest_matches(inp, st.parsed)
    seen_keys: set[str] = set()
    for c in draft.cells:
        if c.item_key not in scope_keys or c.item_key in seen_keys:
            continue
        seen_keys.add(c.item_key)
        lines = [by_no[str(no).strip()] for no in dict.fromkeys(str(n).strip() for n in c.line_nos)
                 if owner.get(str(no).strip()) == c.item_key]
        di = pos.get(c.statement_idx) if c.statement_idx is not None else None
        idx = index_of[di] if di is not None and di < len(index_of) else None
        if not lines and c.status in PRICED_STATUSES:  # the model named no usable line: fall back to the program's guess
            guess = hints.get(c.item_key)
            if guess and guess[0] in by_no and guess[0] not in owner:
                lines = [by_no[guess[0]]]
                owner[guess[0]] = c.item_key
                ctx.warn(f"{st.parsed.bidder}: no line given for {c.item_key}; used the closest line ({guess[0]})")
        status, amount = c.status, sum(ln.amount or 0.0 for ln in lines)
        if status in PRICED_STATUSES and amount <= 0:
            status = "excluded" if lines and any(ln.price_text for ln in lines) else "not_mentioned"
            ctx.warn(f"{st.parsed.bidder}: the model marked {c.item_key} as {c.status} but no priced line carries it; "
                     f"treated as {status}")
        elif status in ("excluded", "not_mentioned") and amount > 0:
            status = "qualified"
            ctx.warn(f"{st.parsed.bidder}: {c.item_key} has a price but the bid also says it is {c.status}; "
                     "kept as qualified, please check")
        st.cells[c.item_key] = (status, lines, idx)
    for k in scope_keys:
        st.cells.setdefault(k, ("not_mentioned", [], None))
    claimed = {ln.line_no for _, lines, _ in st.cells.values() for ln in lines}
    for k, (status, lines, idx) in list(st.cells.items()):  # rescue: an unclaimed priced line that clearly is the item
        if status != "not_mentioned" or lines:
            continue
        cands = [ln for ln in st.parsed.lines if ln.line_no not in claimed and (ln.amount or 0) > 0]
        best = max(cands, key=lambda ln: fuzz.token_set_ratio(normalize(desc[k]), normalize(ln.description)), default=None)
        if best and fuzz.token_set_ratio(normalize(desc[k]), normalize(best.description)) >= RESCUE_MIN:
            claimed.add(best.line_no)
            st.cells[k] = ("included", [best], None)
            ctx.warn(f"{st.parsed.bidder}: line {best.line_no} matches {k} closely; treated as included")
    return findings


def global_rescue(inp: Input, states: dict[str, BidState], ctx: RunContext) -> None:
    """Second pass over bids whose priced lines are still unclaimed while scope items are 'not_mentioned' with no
    sentence about them: match by description (>= GLOBAL_MIN) and by price in line with what the other bidders
    charge for the item. A priced line is part of the bid's price, so it must belong to some item."""
    desc = {x.item_key: x.description for x in inp.package.scope_items}

    def others(item: str, name: str) -> list[float]:
        out = []
        for n, st in states.items():
            status, lines, _ = st.cells.get(item, ("", [], None))
            if n != name and st.readable and status in PRICED_STATUSES and lines:
                out.append(sum(ln.amount or 0.0 for ln in lines))
        return out

    for name, st in states.items():
        if not st.readable:
            continue
        claimed = {ln.line_no for _, lines, _ in st.cells.values() for ln in lines}
        free = [ln for ln in st.parsed.lines if ln.line_no not in claimed and (ln.amount or 0) > 0
                and not ln.is_alternate]
        open_items = [k for k, (status, lines, idx) in st.cells.items()
                      if status == "not_mentioned" and not lines and idx is None]
        pairs = []
        for k in open_items:
            ref = others(k, name)
            med = median(ref) if ref else None
            for ln in free:
                score = int(fuzz.token_set_ratio(normalize(desc[k]), normalize(ln.description)))
                if score >= GLOBAL_MIN and (med is None or 0.65 * med <= ln.amount <= 1.5 * med):
                    pairs.append((score, k, ln))
        used_items: set[str] = set()
        used_lines: set[str] = set()
        for score, k, ln in sorted(pairs, key=lambda t: (-t[0], t[1], t[2].line_no)):
            if k in used_items or ln.line_no in used_lines:
                continue
            used_items.add(k)
            used_lines.add(ln.line_no)
            st.cells[k] = ("included", [ln], None)
            ctx.warn(f"{name}: line {ln.line_no} matched to {k} by description and price (the model had not mapped it)")


def _row_evidence(ctx: RunContext, st: BidState, ln: core.LineRec) -> str | None:
    if st.doc is None or not ln.quote or not ln.locator:
        return None
    return ctx.add_evidence(st.doc.source_id, ln.quote, ln.locator, st.doc.title)


def _cell_models(inp: Input, states: dict[str, BidState], ctx: RunContext) -> tuple[list[MatrixRow], list[CellIn]]:
    rows, cells_in = [], []
    for item in inp.package.scope_items:
        cells = []
        for name, st in states.items():
            if not st.readable:
                continue
            status, lines, idx = st.cells[item.item_key]
            price = round(sum(ln.amount or 0.0 for ln in lines), 2) if lines and status != "excluded" else None
            ev = None
            if idx is not None and idx < len(st.statements) and status in ("excluded", "alternate", "qualified"):
                ev = st.statements[idx].evidence_id
            elif lines:
                ev = _row_evidence(ctx, st, lines[0])
            cells.append(Cell(bidder=name, status=status, price=price, evidence_id=ev))
            cells_in.append(CellIn(name, item.item_key, status, price))
        rows.append(MatrixRow(item_key=item.item_key, cells=cells))
    return rows, cells_in


def _base_total(st: BidState) -> float | None:
    """Sum of governing line amounts, less the lines that belong to alternates (not part of the base price)."""
    if not st.parsed.lines:
        return None
    total = core.bid_total(st.parsed) or 0.0
    alt = {ln.line_no for status, lines, _ in st.cells.values() if status == "alternate" for ln in lines}
    total -= sum(ln.amount or 0.0 for ln in st.parsed.lines if ln.line_no in alt)
    return round(total, 2)


def _mapped_groups(inp: Input, states: dict[str, BidState]) -> list[list[core.LineRec]]:
    """Lines grouped by scope item (one line per bidder, only when the item maps to exactly one line)."""
    groups = []
    for item in inp.package.scope_items:
        g = []
        for st in states.values():
            status, lines, _ = st.cells.get(item.item_key, ("", [], None))
            if status in PRICED_STATUSES and len(lines) == 1:
                g.append(lines[0])
        if len(g) >= 2:
            groups.append(g)
    return groups


def _facts(inp: Input, states: dict[str, BidState], out, base: dict, ranking: list[str], blocked: list[str],
           ctx: RunContext) -> tuple[str, list[dict], str]:
    """The facts text for the narrative, the evidence catalog, and the plain text of the facts (for number checks)."""
    desc = {s.item_key: s.description for s in inp.package.scope_items}
    lines = ["Ranking by leveled total (lowest first):"]
    for i, b in enumerate(ranking, start=1):
        lines.append(f"{i}. {b}: leveled total {money(out.leveled_totals[b])} (base total {money(base[b])})")
    lines.append("Adjustments (median of the other bidders' prices, added to level the bid):")
    for a in out.adjustments:
        lines.append(f"- {a.bidder}: {desc.get(a.item_key, a.item_key)}: {money(a.amount)} ({a.basis.split(';')[-1].strip()})")
    lines.append("Statements found in the bids:")
    catalog: list[dict] = []
    for name, st in states.items():
        for it in st.statements:
            lines.append(f"- {name}: [{it.type}] {it.text}")
            if it.evidence_id:
                catalog.append({"id": it.evidence_id, "bidder": name, "quote": it.text[:160]})
        if st.parsed.stated_total and st.doc:
            ev = ctx.add_evidence(st.doc.source_id, st.parsed.stated_total.quote, st.parsed.stated_total.locator,
                                  st.doc.title)
            catalog.append({"id": ev, "bidder": name, "quote": st.parsed.stated_total.quote[:160]})
    for b in blocked:
        lines.append(f"Bid not priced: {b}")
    text = "\n".join(lines)
    cat = "\n".join(f"{c['id']} ({c['bidder']}): {c['quote']}" for c in catalog)
    return text, catalog, text + "\n" + cat


def _narrative(inp: Input, facts: str, catalog: list[dict], ranking: list[str], blocked: list[str], ctx: RunContext
               ) -> tuple[list[Point], list[Point]]:
    """The model's reasons and risks; numbers and evidence ids are validated, invalid points are dropped."""
    user = (f"<facts>\n{facts}\n</facts>\n<catalog>\n" + "\n".join(f"{c['id']} ({c['bidder']}): {c['quote']}"
                                                                   for c in catalog) + f"\n</catalog>\n\n{NARRATIVE_TASK}")
    resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}],
                   result_model=Narrative, effort="low")
    if resp.parsed is None:
        ctx.warn("the model returned no narrative; plain reasons were written from the facts")
        return [], []
    allowed = allowed_numbers({"facts": facts})
    valid_ids = {c["id"] for c in catalog}
    out: list[list[Point]] = []
    for pts in (resp.parsed.reasons, resp.parsed.risks):
        keep = []
        for p in pts:
            bad = unsupported_numbers(p.text, allowed, len(ranking) + len(blocked))
            if bad:
                ctx.warn(f"dropped a narrative sentence with numbers not in the facts: {bad}")
                continue
            keep.append(Point(text=p.text.strip(), evidence_ids=[e for e in p.evidence_ids if e in valid_ids]))
        out.append(keep)
    return out[0], out[1]


def run(inp: Input, ctx: RunContext) -> Final:
    """Read, level, rank, explain."""
    if len(inp.bids) < 2:
        return Final(result=Result(), status="needs_review", reason="fewer than two bids were given",
                     question="Leveling needs at least two bids; please supply the others.")
    scope_keys = [s.item_key for s in inp.package.scope_items]
    pairs, unreadable = math_hooks.collect(MathInput(bids=inp.bids), ctx)
    states: dict[str, BidState] = {}
    blocked_titles: list[str] = list(unreadable)
    docs_seen: set[str] = set()
    for doc, pb in pairs:
        states[pb.bidder] = BidState(doc, pb, cands=candidates(doc) if doc else [])
        docs_seen.add(doc.source_id if doc else "")
    for ref in inp.bids:  # bids with no readable price table still get their letter read
        doc = ingest_bid(ctx, ref)
        if doc.source_id not in docs_seen:
            name = resolve_bidder(doc, None) or doc.title
            states[name] = BidState(doc, core.ParsedBid(bidder=name), readable=False, cands=candidates(doc))
    # ---- the model reads the prose and maps the lines (one call per group of bids)
    system = ctx.spec.prompt_text()
    drafts: list[BidDraft] = []
    todo = list(states.values())
    for attempt in range(2):  # a second call for bids the first answer left out
        if attempt:
            todo = [st for n, st in states.items() if st.doc is not None and _find_draft(drafts, st, n) is None]
            if not todo:
                break
            ctx.warn(f"asked again for {len(todo)} bid(s) missing from the first reading")
        groups = _groups(todo, input_budget(), inp, MAX_BIDS_PER_CALL if ctx.profile != "private" else 99)

        def read(group: list[BidState]):  # noqa: ANN202
            body = "\n\n".join(_bid_block(st, suggest_matches(inp, st.parsed)) for st in group if st.doc is not None)
            user = f"{_scope_view(inp)}\n\n{body}\n\n{MAP_TASK}"
            return ctx.llm([{"role": "system", "content": system}, {"role": "user", "content": user}],
                           result_model=BatchDraft, effort="medium")  # mechanical reading, aided by program hints

        # groups are independent: run them in parallel in the cloud (the limiter still applies), one by one locally
        workers = 1 if ctx.profile == "private" else min(PARALLEL_CALLS, len(groups))
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            responses = list(pool.map(read, groups))
        for group, resp in zip(groups, responses):
            if resp.parsed is None:
                ctx.warn(f"a group of {len(group)} bids returned no usable reading ({resp.finish_reason})")
                continue
            drafts += resp.parsed.bids
    findings = []
    missing_reading: list[str] = []
    renamed: dict[str, str] = {}
    for name, st in list(states.items()):
        d = _find_draft(drafts, st, name)
        if d is None:
            ctx.warn(f"the model returned no reading of the bid of {name}")
            missing_reading.append(name)
            st.readable = False
            for k in scope_keys:
                st.cells[k] = ("not_mentioned", [], None)
            continue
        better = resolve_bidder(st.doc, d.bidder)  # type: ignore[arg-type]
        if better and normalize(better) != normalize(name) and name == (st.doc.title if st.doc else None):
            renamed[name] = better
        findings += _apply_draft(inp, st, d, scope_keys, ctx)
    global_rescue(inp, states, ctx)
    for old, new in renamed.items():
        st = states.pop(old)
        st.parsed.bidder = new
        for ln in st.parsed.lines:
            ln.bidder = new
        states[new] = st
    names = list(states)
    unread = [n for n, st in states.items() if not st.readable or not st.parsed.lines]
    for n in unread:
        states[n].readable = False
    # ---- Python: math checks, matrix, leveling
    readable = {n: st for n, st in states.items() if st.readable}
    bids = [st.parsed for st in readable.values()]
    errs = core.check_bid_lines(bids, groups=_mapped_groups(inp, readable))
    pairs_for_errors = [(st.doc, st.parsed) for st in readable.values()]
    math_errors, math_findings = math_hooks.to_math_errors(pairs_for_errors, errs, ctx)
    findings += math_findings
    matrix, cells_in = _cell_models(inp, states, ctx)
    base = {n: _base_total(st) for n, st in states.items()}
    out = level(scope_keys, list(readable), cells_in, base, blocked=set(unread))
    for b, k in out.unresolved:
        ctx.warn(f"{b}: no other bidder priced {k}; it could not be plugged")
    ranking = out.ranking
    bidder_totals_base = [BidderTotal(bidder=n, total=base[n]) for n in names]
    bidder_totals_lev = [BidderTotal(bidder=n, total=out.leveled_totals.get(n)) for n in names]
    adjustments = [Adjustment(bidder=a.bidder, item_key=a.item_key, amount=a.amount, basis=a.basis)
                   for a in out.adjustments]
    exclusions = [ExclusionsResult(bidder=n, items=st.statements) for n, st in states.items()]
    # ---- recommendation
    blocked = [n for n in names if n in unread]
    blocked_why = {n: ("no readable price table" if n not in missing_reading else "the model returned no reading")
                   for n in blocked}
    decided = bool(ranking) and not blocked and len(ranking) >= 2
    best = ranking[0] if decided else None
    rec = Recommendation(bidder=best)
    if ranking:
        text, catalog, facts = _facts(inp, states, out, base, ranking, blocked, ctx)
        reasons, risks = _narrative(inp, facts, catalog, ranking, blocked, ctx) if decided else ([], [])
        plain = (f"{ranking[0]} has the lowest leveled total of {money(out.leveled_totals[ranking[0]])} "
                 f"(base total {money(base[ranking[0]])}).")
        if decided:
            if not reasons:
                reasons = [Point(text=plain)]
            rec.reasons = [_cite(p) for p in reasons]
            rec.risks = [_cite(p) for p in risks]
            for p in reasons:
                named = [n for n in names if normalize(n) in normalize(p.text)]
                ids = list(p.evidence_ids) or _any_evidence(states, ranking[0])
                for n in named:  # a finding that names a bidder must also cite a quote that shows the name
                    ev = bidder_evidence(ctx, states[n].doc, n) if states[n].doc else None
                    if ev and ev not in ids:
                        ids.append(ev)
                findings.append(ctx.finding(p.text[:300], ids, 0.85, label="reason", entities=named))
        else:
            rec.risks = [f"Provisional leader among the readable bids: {plain}"]
    for n in blocked:
        rec.risks.append(f"{n}: the price table could not be read, so this bid is not priced or ranked.")
    result = Result(bidders=names, matrix=matrix, exclusions=exclusions, math_errors=math_errors,
                    adjustments=adjustments, base_totals=bidder_totals_base, leveled_totals=bidder_totals_lev,
                    recommendation=rec)
    if blocked:
        return Final(result=result, findings=findings, status="needs_review",
                     reason="a bid could not be priced: " + "; ".join(f"{n} ({blocked_why[n]})" for n in blocked),
                     question="Please supply a readable price schedule, or retry, for: " + "; ".join(blocked) +
                              ". The award cannot be recommended until every bid is priced.")
    if not decided:
        return Final(result=result, findings=findings, status="needs_review",
                     reason="fewer than two bids could be priced and ranked",
                     question="Please check the bids; leveling needs at least two priced bids.")
    return Final(result=result, findings=findings)


def _find_draft(drafts: list[BidDraft], st: BidState, name: str) -> BidDraft | None:
    """The model's reading for a bidder: by source_id when it is the only one for the document, else by name."""
    if st.doc is None:
        return None
    same = [d for d in drafts if d.source_id == st.doc.source_id]
    if len(same) == 1:
        return same[0]
    return next((d for d in same if d.bidder and normalize(d.bidder) == normalize(name)), None)


def _any_evidence(states: dict[str, BidState], bidder: str) -> list[str]:
    st = states[bidder]
    return [it.evidence_id for it in st.statements if it.evidence_id][:1]


def _cite(p: Point) -> str:
    return p.text + (f" [{', '.join(p.evidence_ids)}]" if p.evidence_ids else "")


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """Safety net: the recommended bidder is always the lowest leveled total among the ranked bidders."""
    res = final.result
    if not isinstance(res, Result) or final.status == "failed":
        return final
    ok = ctx.verified_evidence_ids()
    dropped = 0
    for ex in res.exclusions:
        keep = [i for i in ex.items if i.evidence_id in ok]
        dropped += len(ex.items) - len(keep)
        ex.items = keep
    for row in res.matrix:
        for c in row.cells:
            if c.evidence_id and c.evidence_id not in ok:
                c.evidence_id = None
    for e in res.math_errors:
        if e.evidence_id and e.evidence_id not in ok:
            e.evidence_id = None
    if dropped:
        ctx.warn(f"{dropped} statement(s) dropped because their quote could not be verified")
    def _strip(text: str) -> str:  # remove citations of unverified evidence from reasons and risks: "[E1, E9]"
        m = re.search(r" \[(E\d+(?:, E\d+)*)\]$", text)
        if not m:
            return text
        kept = [e for e in m.group(1).split(", ") if e in ok]
        return text[:m.start()] + (f" [{', '.join(kept)}]" if kept else "")
    res.recommendation.reasons = [_strip(t) for t in res.recommendation.reasons]
    res.recommendation.risks = [_strip(t) for t in res.recommendation.risks]
    final.findings = [f for f in final.findings if any(e in ok for e in f.evidence_ids) or not f.evidence_ids]
    totals = {t.bidder: t.total for t in res.leveled_totals if t.total is not None}
    if res.recommendation.bidder and totals:
        lowest = min(totals, key=lambda b: totals[b])
        if res.recommendation.bidder != lowest:
            ctx.warn("recommendation reset to the lowest leveled total")
            res.recommendation.bidder = lowest
    ctx.log("summary", {"bidders": len(res.bidders), "adjustments": len(res.adjustments),
                        "math_errors": len(res.math_errors), "json": json.dumps(
                            {"award": res.recommendation.bidder, "status": final.status})})
    return final
