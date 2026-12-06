"""Item record linker (#26).

prepare (Python): score record pairs with `core`, merge the clear ones, list the grey ones.
run (one LLM call, only when there are grey pairs): the model rules on each grey pair; the hard rule (model number
    and rating) is enforced in Python again when clusters are built, so the model can never override it.
Citations: every record's text is registered as a row of a synthetic "records" document, so findings quote the
    input records verbatim.
"""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, Field

from kaya.engine import ingest
from kaya.engine.context import Final, RunContext
from kaya.specialists.item_record_linker import core
from kaya.specialists.item_record_linker.models import Ambiguous, Cluster, Input, Result

MAX_ASKED = 30
CALL_EFFORT = "low"  # extraction is reading, not reasoning; keeps slow reasoning models fast
CALL_MAX_TOKENS = 3000
LLM_SAME_SCORE = 0.78


class PairVerdict(BaseModel):
    """The model's ruling on one grey pair."""

    pair: int = Field(description="Pair number as given")
    verdict: Literal["same", "different", "unsure"] = Field(description="Same physical item, different, or unsure")
    reason: str = Field(default="", description="One short sentence")


class PairRulings(BaseModel):
    """All rulings."""

    rulings: list[PairVerdict] = Field(default_factory=list)


def _records_document(inp: Input) -> ingest.Document:
    """A synthetic document with one row per record, so record text can be cited with a row locator."""
    sid = "recs_" + hashlib.sha1(json.dumps([r.record_id for r in inp.records]).encode()).hexdigest()[:12]
    units = [ingest.Unit(locator={"row": i}, text=r.text, label=r.record_id) for i, r in enumerate(inp.records, 1)]
    return ingest.Document(sid, "input records", "input records", "records", units)


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """Needs-review for unusable input; otherwise stash the scored pairs for run()."""
    ids = [r.record_id for r in inp.records]
    if len(inp.records) < 2:
        return Final(result=Result(unmatched=ids), status="needs_review", reason="fewer than two records to link",
                     question="Please provide records from at least two systems.")
    if len(set(ids)) != len(ids):
        return Final(result=Result(unmatched=ids), status="needs_review", reason="record ids are not unique",
                     question="Please give every record a unique record_id.")
    doc = _records_document(inp)
    ctx.add_document(doc)
    recs = [core.prepare(r) for r in inp.records]
    pairs = core.candidate_pairs(recs)
    ctx.facts["_recs"] = recs
    ctx.facts["_doc"] = doc
    ctx.facts["_pairs"] = pairs
    return {}


def _ask_text(pairs: list[core.Pair], by_id: dict) -> str:
    out = []
    for i, p in enumerate(pairs, 1):
        a, b = by_id[p.a], by_id[p.b]
        out.append(f"Pair {i}:\n  A [{a.system}] {a.text!r} attributes={a.attributes.model_dump(exclude_none=True)}\n"
                   f"  B [{b.system}] {b.text!r} attributes={b.attributes.model_dump(exclude_none=True)}")
    return "\n".join(out)


def _dedupe_asked(asked: list[core.Pair], recs: list[core.Rec], merges: list[core.Pair]) -> list[core.Pair]:
    """Grey pairs between groups the clear merges already formed: best pair per group pair, none across a conflict."""
    by_id = {r.id: r for r in recs}
    gid = {}
    for n, g in enumerate(core.cluster(recs, merges)):
        for x in g:
            gid[x] = (n, g)
    best: dict[tuple[int, int], core.Pair] = {}
    for p in sorted(asked, key=lambda p: -p.score):
        (na, ga), (nb, gb) = gid[p.a], gid[p.b]
        if na == nb or any(core.hard_conflict(by_id[x], by_id[y]) for x in ga for y in gb):
            continue
        best.setdefault((min(na, nb), max(na, nb)), p)
    return sorted(best.values(), key=lambda p: -p.score)


def run(inp: Input, ctx: RunContext) -> Final:
    """Adjudicate grey pairs with one model call, then build clusters."""
    recs, doc, pairs = ctx.facts.pop("_recs"), ctx.facts.pop("_doc"), ctx.facts.pop("_pairs")
    by_id = {r.record_id: r for r in inp.records}
    rec_of = {r.id: r for r in recs}
    row_of = {r.record_id: i for i, r in enumerate(inp.records, 1)}
    merges = [p for p in pairs if core.classify(p) == "merge"]
    asked = _dedupe_asked([p for p in pairs if core.classify(p) == "ask"], recs, merges)
    skipped = asked[MAX_ASKED:]
    asked = asked[:MAX_ASKED]
    ambiguous: list[Ambiguous] = [Ambiguous(record_ids=[p.a, p.b], reason="similar records but too few details to "
                                            "decide, and the pair was not adjudicated") for p in skipped]
    if asked:
        user = ("Decide for each pair whether the two records describe the same physical item (same product, same "
                "rating).\n\n" + _ask_text(asked, by_id) + "\n\nReturn JSON for PairRulings with one ruling per pair.")
        resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}],
                       result_model=PairRulings, max_tokens=CALL_MAX_TOKENS, effort=CALL_EFFORT)
        rulings = {r.pair: r for r in (resp.parsed.rulings if resp.parsed else [])}
        if resp.parsed is None:
            ctx.warn("the model gave no usable ruling; grey pairs are reported as ambiguous")
        for i, p in enumerate(asked, 1):
            r = rulings.get(i)
            if r is not None and r.verdict == "same" and not core.corroborated(rec_of[p.a], rec_of[p.b]):
                ambiguous.append(Ambiguous(record_ids=[p.a, p.b], reason="the records read alike but share no model "
                                                                         "number, tag or rating"))
            elif r is not None and r.verdict == "same":
                merges.append(core.Pair(p.a, p.b, LLM_SAME_SCORE, f"model judged the records the same item: "
                                        f"{r.reason}".strip(), False))
            elif r is None or r.verdict == "unsure":
                ambiguous.append(Ambiguous(record_ids=[p.a, p.b], reason=(r.reason if r and r.reason else
                                                                         "the records could not be told apart")))
    groups = core.cluster(recs, merges)
    rec_by_id = {r.id: r for r in recs}
    pair_by = {frozenset((p.a, p.b)): p for p in merges}
    clusters, findings, unmatched = [], [], []
    for g in groups:
        if len(g) == 1:
            unmatched.append(g[0])
            continue
        members = [by_id[x] for x in g]
        ps = [pair_by[frozenset((x, y))] for i, x in enumerate(g) for y in g[i + 1:] if frozenset((x, y)) in pair_by]
        conf = round(min(p.score for p in ps), 2) if ps else 0.5
        basis = "; ".join(dict.fromkeys(p.basis for p in sorted(ps, key=lambda p: -p.score)))[:300]
        key = core.make_item_key(members, rec_by_id)
        clusters.append(Cluster(item_key=key, member_ids=g, confidence=conf, basis=basis))
        eids = [ctx.evidence_from_unit(doc, doc.units[row_of[x] - 1]) for x in g]
        ents = [e for m in members for e in (m.attributes.manufacturer, m.attributes.model) if e]
        findings.append(ctx.finding(f"Records {', '.join(g)} describe the same item ({basis})", eids, conf,
                                    label=key, entities=list(dict.fromkeys(ents))))
    ambiguous = [a for a in ambiguous if not any(set(a.record_ids) <= set(c.member_ids) for c in clusters)]
    result = Result(clusters=clusters, unmatched=unmatched, ambiguous=ambiguous)
    if not clusters:
        if ambiguous:
            return Final(result=result, status="needs_review", reason="no records could be linked with confidence",
                         question="; ".join(f"are {' and '.join(a.record_ids)} the same item?" for a in ambiguous[:3]))
        return Final(result=result, status="not_found", reason="no records describe the same item")
    return Final(result=result, findings=findings)


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """Re-check the hard rule on the final clusters and drop clusters whose evidence did not verify."""
    res = final.result
    if not isinstance(res, Result) or not res.clusters:
        return final
    recs = {r.record_id: core.prepare(r) for r in inp.records}
    ok = ctx.verified_evidence_ids()
    keep, dropped = [], []
    for c in res.clusters:
        bad = not ok or any(core.hard_conflict(recs[x], recs[y]) for i, x in enumerate(c.member_ids)
                  for y in c.member_ids[i + 1:])
        (dropped if bad else keep).append(c)
    if dropped:
        ctx.warn("a cluster violated the model-number/rating rule or had unverified evidence and was split")
        res.clusters = keep
        res.unmatched += [x for c in dropped for x in c.member_ids]
    return final
