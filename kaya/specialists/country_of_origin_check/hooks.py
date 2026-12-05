"""Country-of-origin check (#11).

prepare (Python): ingest the documents; stop with needs_review when none can be read.
run (LLM, one call): the model reports an origin statement and a domestic-content statement, each with a quote.
Python: each quote must be found in the cited document and the country must appear in its quote; anything that does
    not verify is dropped. Nothing found is the normal outcome and returns not_found.
"""
from __future__ import annotations

import re

from pydantic import BaseModel, Field

from kaya.engine import config, ingest
from kaya.engine.context import Final, RunContext
from kaya.engine.grounding import normalize, quote_matches
from kaya.specialists.country_of_origin_check.models import Input, Result

CALL_MAX_TOKENS = 3000
PROMPT_RESERVE_TOKENS = 2000
QUERY = ("country of origin made in manufactured in assembled in produced in domestic content buy american "
         "BABA TAA compliant")


class OriginExtraction(BaseModel):
    """What the documents say about origin."""

    docs_cover_product: bool = Field(description="False when no document is about the product")
    origin_country: str | None = Field(default=None, description="Country exactly as written in origin_quote")
    origin_source_id: str | None = Field(default=None)
    origin_page: int | None = Field(default=None)
    origin_quote: str | None = Field(default=None, description="Verbatim statement of where the product is made")
    domestic_source_id: str | None = Field(default=None)
    domestic_page: int | None = Field(default=None)
    domestic_quote: str | None = Field(default=None, description="Verbatim domestic-content statement")
    conflict: bool = Field(default=False, description="Documents disagree and it cannot be resolved")


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """Ingest the documents; needs_review when none can be read."""
    docs = []
    for ref in inp.docs:
        try:
            docs.append(ctx.ingest(ref))
        except Exception as e:
            ctx.warn(f"document {ref.path or ref.url} could not be read: {type(e).__name__}")
    if not docs:
        return Final(result=Result(), status="needs_review", reason="no document could be read",
                     question="Please provide a data sheet, certificate or quote that may state the origin.")
    ctx.facts["doc_ids"] = [d.source_id for d in docs]
    return {}


def _locate(docs: list[ingest.Document], quote: str | None, source_id: str | None, page: int | None):
    if not quote or len(normalize(quote)) < 6:
        return None
    for d in sorted(docs, key=lambda d: 0 if d.source_id == source_id else 1):
        for u in sorted(d.units, key=lambda u: 0 if page is not None and u.locator.get("page") == page else 1):
            if quote_matches(quote, u.text)[0]:
                return d, u
    return None


def run(inp: Input, ctx: RunContext) -> Final:
    """One model call; Python verifies the quotes and that the country is named in its quote."""
    docs = [ctx.documents[s] for s in ctx.facts.pop("doc_ids")]
    p = inp.product
    budget = max(3000, (config.max_input_tokens() - PROMPT_RESERVE_TOKENS) // max(1, len(docs)))
    body = "\n\n".join(ingest.render_for_llm(d, ingest.select_units(d, QUERY, budget), toc=True) for d in docs)
    user = (f"Product: {{'description': {p.description!r}, 'manufacturer': {p.manufacturer!r}, "
            f"'model': {p.model!r}}}\n\n{body}\n\nReturn JSON for OriginExtraction.")
    resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}],
                   result_model=OriginExtraction, max_tokens=CALL_MAX_TOKENS)
    if resp.parsed is None:
        return Final(result=Result(), status="needs_review", reason=f"the model gave no usable answer "
                     f"({resp.finish_reason})", question="The check could not be completed; please review manually.")
    ex = resp.parsed
    if not ex.docs_cover_product:
        return Final(result=Result(), status="needs_review", reason="none of the documents appears to be about "
                     "the product", question="Which document describes this product?")
    origin, claim, eids, findings = None, None, [], []
    hit = _locate(docs, ex.origin_quote, ex.origin_source_id, ex.origin_page)
    if hit and ex.origin_country and re.sub(r"[^a-z0-9]", "", ex.origin_country.lower()) in \
            re.sub(r"[^a-z0-9]", "", normalize(ex.origin_quote or "")):
        doc, unit = hit
        eid = ctx.add_evidence(doc.source_id, ex.origin_quote or "", unit.locator, doc.title)
        origin = ex.origin_country.strip()
        eids.append(eid)
        findings.append(ctx.finding(f"Origin stated as {origin}", [eid], 0.9, label="origin"))
    elif ex.origin_quote or ex.origin_country:
        ctx.warn("an origin statement did not verify against the documents and was dropped")
    hit = _locate(docs, ex.domestic_quote, ex.domestic_source_id, ex.domestic_page)
    if hit:
        doc, unit = hit
        eid = ctx.add_evidence(doc.source_id, ex.domestic_quote or "", unit.locator, doc.title)
        claim = (ex.domestic_quote or "").strip()
        eids.append(eid)
        findings.append(ctx.finding("Domestic-content statement quoted", [eid], 0.9, label="domestic_content"))
    elif ex.domestic_quote:
        ctx.warn("a domestic-content statement did not verify against the documents and was dropped")
    result = Result(origin=origin, domestic_content_claim=claim, evidence_ids=eids)
    if origin is None and claim is None:
        reason = "the documents state a conflicting origin" if ex.conflict else \
            "no country of origin or domestic-content statement was found in the documents"
        return Final(result=result, status="needs_review" if ex.conflict else "not_found", reason=reason,
                     question="Documents conflict on origin; which applies?" if ex.conflict else None)
    if origin is None:  # only a domestic-content statement: keep it, but the origin itself is not established
        return Final(result=result, findings=findings, status="needs_review",
                     reason="a domestic-content statement was found but no country of origin",
                     question="The documents quote a domestic-content statement but not where the product is made. "
                              "Which country of origin applies?")
    return Final(result=result, findings=findings)


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """Drop an origin or claim whose evidence does not verify."""
    res = final.result
    if not isinstance(res, Result) or not res.evidence_ids:
        return final
    ok = ctx.verified_evidence_ids()
    res.evidence_ids = [e for e in res.evidence_ids if e in ok]
    if not res.evidence_ids:
        res.origin, res.domestic_content_claim = None, None
        final.status, final.reason = "not_found", "the quoted origin statements could not be verified"
    return final
