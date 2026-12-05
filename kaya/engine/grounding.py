"""Grounding validator: the only code that sets Evidence.verified (plan.md section 8 item 6).

A quote is verified when, after normalising whitespace, case, quote characters and dashes, it appears in the unit the
locator points at (page, row, spec paragraph, character range or fetched URL snapshot): exactly, or with rapidfuzz
partial_ratio >= 90 provided every number in the quote also appears there. If the cited unit does not contain the
quote but exactly one other unit of the same source does, the locator is corrected and a warning is added.
Entity check: every Finding.entities string must appear (fuzzy >= 90) in that finding's verified evidence or in the
run input; a finding with an unsupported entity is removed. A finding without verified evidence is capped at 0.3.
"""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from kaya.engine.ingest import Document, Unit
from kaya.schemas import Evidence, Finding, Locator

FUZZY_MIN = 90
_QUOTES = str.maketrans({"‘": "'", "’": "'", "‚": "'", "‛": "'", "“": '"', "”": '"',
                         "„": '"', "–": "-", "—": "-", "−": "-", " ": " ", "´": "'",
                         "`": "'"})
_NUM_RE = re.compile(r"\d+(?:[.,]\d+)*")


def normalize(text: str) -> str:
    """Lower-case, unify quote characters and dashes, collapse whitespace."""
    return re.sub(r"\s+", " ", (text or "").translate(_QUOTES).lower()).strip()


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUM_RE.findall(text)}


def quote_matches(quote: str, text: str) -> tuple[bool, int | None]:
    """(matched, char offset in the normalised text or None) for a quote against a unit text."""
    q, t = normalize(quote), normalize(text)
    if not q:
        return False, None
    pos = t.find(q)
    if pos >= 0:
        return True, pos
    if len(q) < 8:
        return False, None
    if fuzz.partial_ratio(q, t) >= FUZZY_MIN and _numbers(q) <= _numbers(t):
        return True, None
    return False, None


def _units_for(doc: Document, loc: Locator) -> list[Unit]:
    if doc.kind in ("web", "html", "text") and not (loc.char_start is not None or loc.page or loc.row):
        return list(doc.units)
    units = doc.find_units(loc)
    if doc.kind == "pdf" and loc.section and doc.meta.get("spec_paragraphs"):
        # a spec paragraph parsed from the PDF may run across a page break: check its parsed text too
        ref = loc.section.strip()
        units += [Unit(locator={"page": p.get("page"), "section": p["ref"]}, text=p["text"], label=p["ref"])
                  for p in doc.meta["spec_paragraphs"] if p["ref"] == ref]
    return units


def verify_one(ev: Evidence, docs: dict[str, Document]) -> tuple[bool, Locator | None, str | None]:
    """Check one evidence item. Returns (verified, corrected locator or None, warning or None)."""
    doc = docs.get(ev.source_id)
    if doc is None and ev.locator.url:
        doc = next((d for d in docs.values() if d.meta.get("url") == ev.locator.url), None)
    if doc is None:
        return False, None, f"{ev.id}: source {ev.source_id} was not ingested or fetched in this run"
    for u in _units_for(doc, ev.locator):
        ok, _ = quote_matches(ev.quote, u.text)
        if ok:
            return True, None, None
    hits = [u for u in doc.units if quote_matches(ev.quote, u.text)[0]]
    if len(hits) == 1:
        new = Locator(**{**hits[0].locator, **({"url": ev.locator.url} if ev.locator.url else {})})
        return True, new, f"{ev.id}: locator corrected to {hits[0].label}"
    if len(hits) > 1:
        return False, None, f"{ev.id}: quote found at several places but not at the cited locator"
    return False, None, f"{ev.id}: quote not found in {doc.title}"


def ground(evidence: list[Evidence], findings: list[Finding], docs: dict[str, Document],
           input_text: str = "") -> tuple[list[Evidence], list[Finding], list[str]]:
    """Verify all evidence, cap unsupported findings, drop findings with unsupported entities.

    Returns (evidence, findings, warnings). Evidence.verified is overwritten here, whatever it was before.
    """
    warnings: list[str] = []
    out_ev: list[Evidence] = []
    for ev in evidence:
        ok, new_loc, warn = verify_one(ev, docs)
        ev = ev.model_copy(update={"verified": ok, **({"locator": new_loc} if new_loc else {})})
        if warn:
            warnings.append(warn)
        out_ev.append(ev)
    by_id = {e.id: e for e in out_ev}
    norm_input = normalize(input_text)
    out_f: list[Finding] = []
    for f in findings:
        verified = [by_id[i] for i in f.evidence_ids if i in by_id and by_id[i].verified]
        support = norm_input + " " + " ".join(normalize(e.quote) for e in verified)
        bad = [ent for ent in f.entities if ent and not _entity_supported(ent, support)]
        if bad:
            warnings.append(f"{f.id} removed: entities not found in its evidence or the input: {bad}")
            continue
        if not verified:
            warnings.append(f"{f.id}: no verified evidence; confidence capped at 0.3")
            f = f.model_copy(update={"confidence": min(f.confidence, 0.3)})
        out_f.append(f)
    return out_ev, out_f, warnings


def _entity_supported(entity: str, support: str) -> bool:
    e = normalize(entity)
    if not e:
        return True
    if e in support:
        return True
    return len(e) >= 4 and fuzz.partial_ratio(e, support) >= FUZZY_MIN
