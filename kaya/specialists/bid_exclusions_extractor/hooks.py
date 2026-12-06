"""Bid exclusions and qualifications extractor (#16).

prepare (Python): ingest the bid; stop with needs_review when it has no readable text (a scan or an image).
candidates (Python): sentences of the bid with a cue word (exclusion, condition, assumption, alternate, clarification,
    validity), numbered in reading order, so that coverage does not depend on the model.
run (LLM, one call, a few for very long bids): the model judges each numbered candidate (keep or not, type, what it
    affects) and adds statements the cues missed. It never writes the evidence or the locator.
assemble (Python, shared with bid_leveling): every quote must be found in the bid (else the statement is dropped with a
    warning); the item text is the verbatim quote; evidence = the quote at the unit (page, or sheet and row) that
    contains it; duplicates are merged; the bidder name must occur in the bid text.
"""
from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from kaya.engine import config, ingest
from kaya.engine.context import Final, RunContext
from kaya.engine.grounding import normalize, quote_matches
from kaya.specialists.bid_exclusions_extractor.models import ExclusionItem, Input, Result
from kaya.specialists.bid_math_checker.core import find_bidder

STATEMENT_TYPES = ("exclusion", "clarification", "condition", "assumption", "alternate", "validity")
MIN_TEXT_CHARS = 150
FOOTER_RE = re.compile(r"synthetic test document, kaya hackathon[^\n]*", re.I)
FOCUS_QUERY = ("excluded exclusion not included by others assumes assumption condition conditional subject to "
               "alternate optional valid validity clarification qualification price based on")


_CUES = (
    ("validity", re.compile(r"\bvalid(?:ity)?\b|\bexpir\w+|\bremains? (?:open|in effect|firm)\b|\b(?:good|firm|held) for\b",
                            re.I)),
    ("alternate", re.compile(r"\balternat(?:e|es|ive|ives)\b|\boption(?:al|s)?\b|\bin lieu of\b|\bdeduct\w*|"
                             r"\badd-on\b", re.I)),
    ("exclusion", re.compile(r"\bexclu\w*|\bnot (?:be )?(?:included|include|provided|supplied|furnished|priced|quoted|"
                             r"covered|cover|part of|responsible)\b|\bby (?:others|owner|the owner|purchaser|the "
                             r"purchaser|client|the client)\b|\bleft out\b|\bomit(?:ted)?\b|\bexcept(?:ing)?\b|"
                             r"\bno allowance\b|\bdoes not (?:cover|include)\b|\bnot in (?:our|the) (?:price|scope|bid|"
                             r"proposal)\b", re.I)),
    ("condition", re.compile(r"\bconditional\b|\bsubject to\b|\bcontingent\b|\bprovided that\b|\bonly if\b|"
                             r"\bunless\b|\bdepend(?:s|ent)? on\b|\bon condition\b", re.I)),
    ("assumption", re.compile(r"\bassum\w+|\bbased (?:up)?on\b|\bpresum\w+|\bwe have allowed\b|\ballowance\b|"
                              r"\bon the basis\b", re.I)),
    ("clarification", re.compile(r"\bclarif\w+|\bfor clarity\b|\bplease note\b|\bnote that\b|\bunderstood that\b",
                                 re.I)),
)
_BULLET = re.compile(r"(?m)^[ \t]*(?:[-\u2022*\u2013\u25cf]|\(?[a-zA-Z0-9]{1,2}[.)])[ \t]+(?=\S)")
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")




class StatementDraft(BaseModel):
    """One statement the model found in a bid."""

    type: Literal["exclusion", "clarification", "condition", "assumption", "alternate", "validity"] = Field(
        description="exclusion: something not included in the price; clarification: a point the bidder clarifies; "
                    "condition: the price or offer holds only if something happens; assumption: the price is based on "
                    "a stated assumption; alternate: an item offered separately or instead of the base scope; "
                    "validity: how long the price or offer stays valid")
    affects: str | None = Field(default=None, description="Scope item or area the statement affects, in a few words; "
                                "null for a general statement")
    quote: str = Field(description="The sentence of the bid that states it, copied character for character")


class Decision(BaseModel):
    """The model's judgement of one numbered candidate sentence."""

    n: int = Field(description="Candidate number, as given")
    keep: bool = Field(description="True when the sentence really limits, qualifies or conditions the price or scope; "
                       "false for greetings, promises and ordinary confirmations")
    type: Literal["exclusion", "clarification", "condition", "assumption", "alternate", "validity"] = Field(
        description="Type of statement (ignored when keep is false)")
    affects: str | None = Field(default=None, description="Scope item or area affected, a few words; null if general")


class Judgement(BaseModel):
    """What the model says about one bid."""

    is_bid: bool = Field(default=True, description="False when the document is not a bid, quotation or proposal "
                         "submitted by a company (for example a specification, a drawing list or an unrelated letter)")
    bidder: str | None = Field(default=None, description="Name of the company submitting the bid, as written in it")
    decisions: list[Decision] = Field(default_factory=list, description="One entry per numbered candidate")
    extra: list[StatementDraft] = Field(default_factory=list, description="Statements of the bid that are not among "
                                        "the candidates, each quoted as one sentence")


TASK = (
    "Find every statement in the bid above that limits, qualifies or conditions the price or the scope offered.\n"
    "A program pre-selected the numbered candidate sentences by keywords. For each candidate give `keep` (true only "
    "when it really limits, qualifies or conditions the price or scope), its `type` and what it `affects`.\n"
    "- Types: exclusion (not included, excluded, by others, left out), clarification, condition (only if/subject to), "
    "assumption (price assumes or is based on), alternate (offered separately or instead of the base scope), "
    "validity (how long the price or offer stays valid).\n"
    "- Greetings, company descriptions, generic promises and ordinary confirmations that the bid responds to the "
    "request documents are not statements: keep=false.\n"
    "- If the bid holds a statement that is not a candidate, add it to `extra`: `quote` is one sentence copied "
    "character for character (never join sentences, never use '...').\n"
    "- Give the bidder's company name as written in the bid. Set `is_bid` to false if the document is not a bid, "
    "quotation or proposal from a company.\n"
    "Return JSON: {\"is_bid\": true, \"bidder\": ..., \"decisions\": [{\"n\": 1, \"keep\": true, \"type\": ..., "
    "\"affects\": ...}], \"extra\": [...]}."
)


@dataclass
class Cand:
    """A sentence of the bid that carries a cue word (a candidate statement)."""

    n: int
    text: str
    cue: str
    unit: int  # index of the unit (page, row) it comes from


def candidates(doc: ingest.Document) -> list[Cand]:
    """Sentences of the bid with a cue word for exclusions, conditions, assumptions, alternates, clarifications or
    validity, numbered from 1 in reading order. Deterministic; the model judges them."""
    out: list[Cand] = []
    for ui, u in enumerate(doc.units):
        raw = FOOTER_RE.sub("", u.text)
        raw = _BULLET.sub("\n\x00", raw)  # a bullet or numbered item starts a new segment
        for seg in re.split(r"\x00|;\s", raw):
            text = re.sub(r"\s+", " ", seg).strip(" -\u2022*\u2013\n")
            for sent in _SENT.split(text):
                sent = sent.strip()
                if len(sent) <= 15:
                    continue
                for typ, rx in _CUES:
                    if rx.search(sent):
                        out.append(Cand(len(out) + 1, sent[:500], typ, ui))
                        break
    return out


def render_candidates(cands: list[Cand]) -> str:
    """The candidate list for the prompt."""
    return "<candidates>\n" + "\n".join(f"{c.n}. {c.text}" for c in cands) + "\n</candidates>"


def drafts_from(cands: list[Cand], decisions: list[Decision], extra: list[StatementDraft],
                ) -> tuple[list[StatementDraft], dict[int, int]]:
    """Statement drafts from the model's decisions: kept candidates in reading order (typed by the model; a candidate the
    model left out is kept with its cue type when the cue is strong), then the model's extra statements.
    Also returns candidate number -> index in the draft list."""
    by_n = {d.n: d for d in decisions}
    out: list[StatementDraft] = []
    pos: dict[int, int] = {}
    for c in cands:
        d = by_n.get(c.n)
        if d is None:
            if c.cue in ("exclusion", "alternate", "validity", "condition"):
                pos[c.n] = len(out)
                out.append(StatementDraft(type=c.cue, affects=None, quote=c.text))
        elif d.keep:
            pos[c.n] = len(out)
            out.append(StatementDraft(type=d.type, affects=d.affects, quote=c.text))
    return out + list(extra), pos


def bid_path(ctx: RunContext, ref) -> str:  # noqa: ANN001 (DocumentRef or dict)
    """The bid file's path resolved for this run (a cached document may carry the path of an earlier run)."""
    return str(ingest.resolve_path(ref, ctx.base_dir))


def ingest_bid(ctx: RunContext, ref) -> ingest.Document:  # noqa: ANN001 (DocumentRef or dict)
    """Ingest a bid. For XLSX files, add the text the engine's reader leaves out: sheets with no row of two or more
    filled cells (single-column letters) and rows above a sheet's first table header. Those rows become units with a
    sheet name and character range as locator, so quotes from them can be cited and verified."""
    doc = ctx.ingest(ref)
    if doc.kind != "xlsx":
        return doc
    import openpyxl

    try:
        wb = openpyxl.load_workbook(bid_path(ctx, ref), data_only=True, read_only=True)
    except Exception:  # noqa: BLE001 (a damaged workbook stays as the engine read it)
        return doc
    extra: list[ingest.Unit] = []
    for ws in wb.worksheets:
        rows = [["" if c is None else str(c).strip() for c in r] for r in ws.iter_rows(values_only=True)]
        hdr = next((i for i, r in enumerate(rows) if sum(1 for c in r if c) >= 2), None)
        loose = rows if hdr is None else rows[:hdr]
        pos = 0
        for r in loose:
            text = " | ".join(c for c in r if c)
            if text and "Synthetic test document" not in text:
                extra.append(ingest.Unit(locator={"sheet": ws.title, "char_start": pos, "char_end": pos + len(text)},
                                         text=text, label=f"{ws.title} chars {pos}-{pos + len(text)}"))
                pos += len(text) + 1
    if not extra:
        return doc
    merged = dataclasses.replace(doc, units=list(doc.units) + extra)
    ctx.add_document(merged)
    return merged


def word_count(text: str) -> int:
    """Number of word-like tokens (3+ letters): separates real OCR text from the noise OCR makes of a blurred page."""
    return len(re.findall(r"[A-Za-z]{3,}", text or ""))


def ocr_readable_pages(doc: ingest.Document) -> set[int]:
    """Pages whose text came from OCR and holds enough words to be read (a blurred page gives noise instead)."""
    return {u.locator["page"] for u in doc.units if u.extra.get("ocr") and "page" in u.locator
            and word_count(u.text) >= 20}


def body_text(doc: ingest.Document) -> str:
    """The bid's text without the synthetic-document footer."""
    return FOOTER_RE.sub("", doc.full_text())


def is_readable(doc: ingest.Document) -> bool:
    """True when the document has enough text to read (a scanned or image-only bid does not)."""
    return len(re.sub(r"\W", "", body_text(doc))) >= MIN_TEXT_CHARS


def render_for_llm(doc: ingest.Document, budget_tokens: int) -> str:
    """The whole bid when it fits the budget, else its best-matching units for the extraction task."""
    if ingest.estimate_tokens(doc.full_text()) <= budget_tokens:
        return ingest.render_for_llm(doc)
    return ingest.render_for_llm(doc, ingest.select_units(doc, FOCUS_QUERY, budget_tokens), toc=True)


def input_budget() -> int:
    """Token budget for the document part of a prompt."""
    return max(1500, min(config.max_input_tokens() - 3500, 24000))


def recover_sentences(quote: str) -> list[StatementDraft]:
    """When a model joins several sentences into one quote, split it and type each sentence by cue words.
    Sentences without a cue are not statements and are dropped."""
    out = []
    for sent in _SENT.split(re.sub(r"\s*\.\.\.\s*", " ", quote)):
        sent = sent.strip()
        for typ, rx in _CUES:
            if len(sent) > 15 and rx.search(sent):
                out.append(StatementDraft(type=typ, affects=None, quote=sent))
                break
    return out


def locate(doc: ingest.Document, quote: str) -> ingest.Unit | None:
    """The unit (page or row) that contains the quote, or None when the quote is not in the document."""
    for u in doc.units:
        if quote_matches(quote, u.text)[0]:
            return u
    return None


def resolve_bidder(doc: ingest.Document, claimed: str | None) -> str | None:
    """The bidder name: the model's when it occurs in the bid text, else a labelled name found by a rule."""
    text = normalize(doc.full_text())
    if claimed and (normalize(claimed) in text or fuzz.partial_ratio(normalize(claimed), text) >= 95):
        return claimed.strip()
    return find_bidder(doc.full_text())


def assemble(doc: ingest.Document, drafts: list[StatementDraft], ctx: RunContext,
             ) -> tuple[list[ExclusionItem], list, list[int | None]]:
    """Verified items, findings, and for each draft the index of the item it became (None when dropped).

    Unverifiable quotes are dropped with a warning; duplicates (same unit, near-identical quote) are merged."""
    items: list[ExclusionItem] = []
    findings = []
    index_of: list[int | None] = []
    seen: list[tuple[int, str, int]] = []
    expanded: list[StatementDraft] = []
    for d in drafts:  # a quote that is not in the bid but holds several sentences is split and typed by cue words
        q = re.sub(r"\s+", " ", d.quote or "").strip()
        if q and len(q) > 160 and locate(doc, q) is None:
            parts = recover_sentences(q)
            if parts:
                ctx.warn("a statement quote joined several sentences; it was split and typed by cue words")
                expanded += parts
                continue
        expanded.append(d)
    for d in expanded:
        quote = re.sub(r"\s+", " ", d.quote or "").strip()
        unit = locate(doc, quote) if quote else None
        if unit is None:
            ctx.warn(f"dropped a {d.type} statement whose quote was not found in {doc.title}")
            index_of.append(None)
            continue
        key = id(unit)
        dup = next((i for k, q, i in seen if k == key and fuzz.ratio(normalize(quote), normalize(q)) >= 95),
                   None)
        if dup is not None:
            index_of.append(dup)
            continue
        seen.append((key, quote, len(items)))
        index_of.append(len(items))
        ev = ctx.add_evidence(doc.source_id, quote, unit.locator, doc.title)
        items.append(ExclusionItem(type=d.type, text=quote, affects=(d.affects or None), evidence_id=ev))
        findings.append(ctx.finding(f"{d.type}: {quote}"[:300], [ev], 0.8 if unit.extra.get("ocr") else 0.9,
                                    label=d.type))
    return items, findings, index_of


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """Ingest the bid; short-circuit with needs_review when it has no readable text."""
    doc = ingest_bid(ctx, inp.bid_doc)
    if not is_readable(doc):
        return Final(result=Result(bidder=None, items=[]), status="needs_review",
                     reason="the bid has no readable text (it may be a scan or an image)",
                     question=f"'{doc.title}' could not be read as text. Please supply a text version or the "
                              "exclusions and qualifications by hand.")
    ctx.facts["doc_source_id"] = doc.source_id
    return {}


def run(inp: Input, ctx: RunContext) -> Final:
    """One judgement call per slice of the bid (one slice for ordinary bids), then Python assembles the result."""
    doc = ctx.documents[ctx.facts.pop("doc_source_id")]
    system = ctx.spec.prompt_text()
    cands = candidates(doc)
    decisions: list[Decision] = []
    extra: list[StatementDraft] = []
    claimed: str | None = None
    failed = 0
    not_bid = 0
    slices = _slices(doc, input_budget())
    index = {id(u): i for i, u in enumerate(doc.units)}
    for part in slices:
        ids = {index[id(u)] for u in part}
        part_c = [c for c in cands if c.unit in ids]
        user = f"{ingest.render_for_llm(doc, part)}\n\n{render_candidates(part_c)}\n\n{TASK}"
        resp = ctx.llm([{"role": "system", "content": system}, {"role": "user", "content": user}],
                       result_model=Judgement)
        if resp.parsed is None:
            failed += 1
            ctx.warn(f"one slice of the bid returned no usable answer ({resp.finish_reason})")
            continue
        if not resp.parsed.is_bid:
            not_bid += 1
        decisions += resp.parsed.decisions
        extra += resp.parsed.extra
        claimed = claimed or resp.parsed.bidder
    if not_bid == len(slices):
        return Final(result=Result(bidder=None, items=[]), status="needs_review",
                     reason="the document does not look like a bid, quotation or proposal",
                     question=f"'{doc.title}' does not look like a bid. Which document holds the bid?")
    drafts, _ = drafts_from(cands, decisions, extra)
    items, findings, _ = assemble(doc, drafts, ctx)
    bidder = resolve_bidder(doc, claimed)
    if bidder:
        findings = [f.model_copy(update={"entities": [bidder]}) if normalize(bidder) in normalize(
            next((e.quote for e in ctx.evidence if e.id in f.evidence_ids), "")) else f for f in findings]
    result = Result(bidder=bidder, items=items)
    if failed == len(slices):
        return Final(result=result, findings=findings, status="needs_review",
                     reason="the model returned no usable answer; the statements listed are keyword matches only",
                     question="The bid could not be judged by the model; please review the statements and the bid.")
    if failed:
        return Final(result=result, findings=findings, status="needs_review",
                     reason=f"{failed} of {len(slices)} slices of the bid returned no usable answer",
                     question="Part of the bid could not be processed; please review the rest manually.")
    if bidder is None:
        ctx.warn("the bidder name could not be confirmed in the bid text")
    if not items:
        return Final(result=result, findings=findings, confidence=0.75)
    return Final(result=result, findings=findings)


def _slices(doc: ingest.Document, budget: int) -> list[list[ingest.Unit]]:
    """Units grouped into slices that each fit the token budget (usually a single slice)."""
    out, cur, used = [], [], 0
    for u in doc.units:
        cost = ingest.estimate_tokens(u.text) + 12
        if cur and used + cost > budget:
            out.append(cur)
            cur, used = [], 0
        cur.append(u)
        used += cost
    if cur:
        out.append(cur)
    return out or [[]]


def bidder_evidence(ctx: RunContext, doc: ingest.Document, bidder: str) -> str | None:
    """Evidence id of a short quote that shows the bidder's name in the bid (so findings can name the bidder)."""
    nb = normalize(bidder)
    for u in doc.units:
        if nb and nb in normalize(u.text):
            m = re.search(re.escape(bidder), u.text, re.I)
            if not m:
                continue
            start = max(0, m.start() - 20)
            quote = u.text[start:m.end() + 20].strip()
            return ctx.add_evidence(doc.source_id, quote, u.locator, doc.title)
    return None


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """Drop statements whose evidence the grounding check does not verify (and the findings that rest only on it)."""
    res = final.result
    if not isinstance(res, Result) or final.status == "failed":
        return final
    ok = ctx.verified_evidence_ids()
    keep = [i for i in res.items if i.evidence_id in ok]
    if len(keep) != len(res.items):
        ctx.warn(f"{len(res.items) - len(keep)} statement(s) dropped because their quote could not be verified")
        res.items = keep
        final.findings = [f for f in final.findings if any(e in ok for e in f.evidence_ids)]
    return final
