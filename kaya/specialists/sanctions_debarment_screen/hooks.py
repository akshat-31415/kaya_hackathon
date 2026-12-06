"""#8 sanctions_debarment_screen: Python screening against OFAC SDN and the trade.gov CSL; a light model call only
for borderline scores (85 to under 95).

prepare: screen every name (kaya.lookups.screening), de-duplicate the SDN entries that sit in both files, and finish
    without any model call when no score is borderline.
run: one `light` call adjudicates the borderline matches using country and address; a match is dropped only on a
    clear "different" verdict. Strong matches (>= 95) are never adjudicated or dropped.
Evidence: the list file row of each match (quote = the entry name exactly as written in that row).
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.engine.context import Final, RunContext
from kaya.engine.llm import RunTimeout
from kaya.lookups import screening
from kaya.schemas import DocumentRef
from kaya.specialists.sanctions_debarment_screen import core
from kaya.specialists.sanctions_debarment_screen.models import Input, Match, Result


class Verdict(BaseModel):
    """The model's call on one borderline match."""

    index: int = Field(description="Index of the candidate as given")
    verdict: Literal["same", "different", "unclear"] = Field(
        description="same: the listed party is very likely the queried party; different: clearly another party; "
                    "unclear: cannot tell")
    reason: str = Field(description="One short sentence naming the deciding facts")


class Verdicts(BaseModel):
    """Verdicts for all candidates."""

    verdicts: list[Verdict] = Field(default_factory=list)


TASK = (
    "Each candidate pairs a queried name with a sanctions or debarment list entry whose name is similar (a fuzzy "
    "score of 85 to under 95 out of 100). Decide whether the listed party is the same company or person as the "
    "queried one.\n"
    "- same: the names differ only by a typo, word order, a dropped legal suffix or transliteration, and no country "
    "or address detail contradicts it.\n"
    "- different: a clearly different name once the shared words are set aside, or a stated country that conflicts "
    "with the entry's country or address.\n"
    "- unclear: anything else (never guess).\n"
    "A missing queried country is not a conflict. Return JSON {\"verdicts\": [{\"index\", \"verdict\", \"reason\"}]} "
    "with one verdict per candidate."
)


def _countries(inp: Input) -> list[str | None]:
    n = len(inp.names)
    cs = [c.strip() for c in (inp.countries or [])]
    if len(cs) == n:
        return [c or None for c in cs]
    if len(cs) == 1:
        return [cs[0] or None] * n
    return [None] * n


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """Screen all names; finish here when nothing is borderline."""
    names = [n.strip() for n in inp.names if n and n.strip()]
    if not names:
        return Final(result=Result(), status="needs_review", reason="no names were given to screen",
                     question="Which company or person names should be screened?")
    countries = dict(zip([n.strip() for n in inp.names], _countries(inp)))
    hits = []
    for n in dict.fromkeys(names):
        hits += screening.screen(n, threshold=core.THRESHOLD, country=countries.get(n))
    matches = core.dedupe(hits)
    # a query that already has a strong match: its borderline siblings are near-certainly noise (precision)
    strong = {m.query for m in matches if core.band(m.score) == "strong"}
    matches = [m for m in matches if not (m.query in strong and core.band(m.score) == "borderline")]
    ctx.facts["names"] = list(dict.fromkeys(names))
    ctx.facts["matches"] = matches
    if not core.borderline(matches):
        return _finish(ctx, matches, {})
    return {}


def run(inp: Input, ctx: RunContext) -> Final:
    """Adjudicate borderline matches with one light call, then assemble."""
    matches = ctx.facts["matches"]
    cands = [(i, m) for i, m in enumerate(matches) if core.band(m.score) == "borderline"]
    lines = []
    for i, m in cands:
        lines.append(f'<candidate index="{i}" queried_name="{m.query}" queried_country="{_q_country(inp, m.query)}" '
                     f'list="{m.list_name}" listed_name="{m.matched_name}" primary_listed_name="{m.primary_name}" '
                     f'listed_country="{m.country or ""}" listed_address="{(m.address or "")[:200]}" '
                     f'programs="{m.programs}" score="{m.score}"/>')
    messages = [{"role": "system", "content": ctx.spec.prompt_text()},
                {"role": "user", "content": "<candidates>\n" + "\n".join(lines) + "\n</candidates>\n\n" + TASK}]
    verdicts: dict[int, str] = {}
    reasons: dict[int, str] = {}
    try:
        resp = ctx.llm(messages, result_model=Verdicts, role="light", effort="low")
        if resp.parsed is not None:
            for v in resp.parsed.verdicts:
                verdicts[v.index] = v.verdict
                reasons[v.index] = v.reason
        else:
            ctx.warn("adjudication returned no answer; every borderline match was kept")
    except RunTimeout:
        raise
    except Exception as e:  # screening must not fail because the adjudicator is down: keep the matches
        ctx.warn(f"adjudication unavailable ({type(e).__name__}); every borderline match was kept")
    return _finish(ctx, matches, verdicts, reasons)


def _q_country(inp: Input, query: str) -> str:
    names = [n.strip() for n in inp.names]
    cs = _countries(inp)
    return next((c or "" for n, c in zip(names, cs) if n == query), "")


def _row_evidence(ctx: RunContext, source_file: str, row: int, quote: str, title: str) -> str | None:
    paths = dict(zip(("ofac_sdn.csv", "trade_gov_consolidated_screening_list.csv"), screening.default_paths()))
    path = paths.get(source_file)
    if path is None:
        return None
    doc = ctx.ingest(DocumentRef(path=str(path)))
    # the OFAC file has no header row: the ingester uses its first line as the header, so data rows shift by one
    r = row - 1 if source_file == "ofac_sdn.csv" else row
    units = doc.find_units({"row": r}) if r >= 1 else []
    if not units:
        return None
    return ctx.add_evidence(doc.source_id, quote, units[0].locator, title)


def _evidence(ctx: RunContext, m: screening.Match) -> str | None:
    """Evidence id for the list row of a match (None when the row cannot be addressed).

    The first line of the OFAC file cannot be cited as a row (the ingester treats it as a header); for that entry the
    copy of the same SDN entry in the CSL file is cited instead.
    """
    title = f"{m.list_name} ({m.source_file})"
    eid = _row_evidence(ctx, m.source_file, m.row, m.matched_name, title)
    if eid is None and m.source_file == "ofac_sdn.csv":
        for e in screening.load_csl():
            if "SDN" in e.list_name and e.entry_id == m.entry_id and e.name == m.primary_name:
                return _row_evidence(ctx, e.source_file, e.row, m.matched_name, f"{e.list_name} ({e.source_file})")
    return eid


def _finish(ctx: RunContext, matches: list, verdicts: dict[int, str], reasons: dict[int, str] | None = None) -> Final:
    reasons = reasons or {}
    kept = core.apply_verdicts(matches, verdicts)
    dropped = [m for m in matches if m not in kept]
    for m in dropped:
        ctx.warn(f"borderline match dropped after adjudication: {m.query!r} vs {m.matched_name!r} ({m.list_name})")
    names = ctx.facts["names"]
    out, findings, unclear = [], [], []
    for m in kept:
        eid = _evidence(ctx, m)
        out.append(Match(query=m.query, list_name=m.list_name, matched_name=m.matched_name, score=m.score,
                         entry_id=m.entry_id or None, programs=core.split_programs(m.programs), country=m.country,
                         evidence_id=eid))
        strong = core.band(m.score) == "strong"
        idx = matches.index(m)
        if not strong and verdicts.get(idx) != "same":
            unclear.append(m)
        conf = 0.95 if strong else (0.85 if verdicts.get(idx) == "same" else 0.6)
        how = "strong match" if strong else f"borderline match ({reasons.get(idx) or 'not adjudicated'})"
        findings.append(ctx.finding(
            f'"{m.query}" matches "{m.matched_name}" on {m.list_name} (score {m.score}, {how})',
            [eid] if eid else [], conf, label="match", entities=[m.query, m.matched_name]))
    result = Result(matches=out, clear=core.clear_names(names, kept))
    if not out:
        return Final(result=result, status="not_found", confidence=0.9,
                     reason="no name scored 85 or higher against the OFAC SDN list or the trade.gov Consolidated "
                            "Screening List files in this repository")
    if unclear:
        return Final(result=result, findings=findings, status="needs_review", confidence=0.6,
                     reason="a borderline match could not be settled automatically",
                     question="Is " + "; ".join(f'"{m.query}" the same party as "{m.matched_name}" ({m.list_name})'
                                                for m in unclear[:3]) + "?")
    return Final(result=result, findings=findings, confidence=0.9)
