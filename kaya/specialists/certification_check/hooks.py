"""Certification check (#10).

prepare (Python): ingest the documents; stop with needs_review when none can be read.
run (LLM, one call): the model decides confirmed / not_found / contradicted per claim and quotes its evidence.
Python: a verdict other than not_found stands only when the quote is found in the cited document and contains the
    claimed identifier (its numbers, else its words); otherwise the claim becomes not_found. Evidence and findings
    are registered here; the engine verifies them again.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from kaya.engine import config, ingest
from kaya.engine.context import Final, RunContext
from kaya.engine.grounding import normalize, quote_matches
from kaya.specialists.certification_check.models import CertStatus, Input, Result

CALL_MAX_TOKENS = 4000
PROMPT_RESERVE_TOKENS = 2500


class CertVerdict(BaseModel):
    """The model's verdict for one claim."""

    cert: str = Field(description="The claim exactly as given")
    status: Literal["confirmed", "not_found", "contradicted"]
    source_id: str | None = Field(default=None, description="source_id of the document holding the quote")
    page: int | None = Field(default=None, description="Page number of the quote, if the document has pages")
    quote: str | None = Field(default=None, description="Verbatim statement (at most 250 characters); null for not_found")


class CertExtraction(BaseModel):
    """All verdicts for one product."""

    docs_cover_product: bool = Field(description="False when none of the documents is about the product")
    verdicts: list[CertVerdict] = Field(default_factory=list)


def _id(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


GENERIC = {"and", "the", "for", "listed", "listing", "certified", "certification", "compliant", "approved"}


def identifier_in(claim: str, quote: str, contradicted: bool = False) -> bool:
    """True when the claimed identifier appears in the quote.

    confirmed: every number-bearing token of the claim (else every distinctive word) must be in the quote.
    contradicted: the quote may print a different number (a different tier, rating or edition), so at least half of
    the claim's words must be in it.
    """
    q = normalize(quote).lower()

    def has(token: str) -> bool:  # whole token only: "891" must not match inside "8910"
        return re.search(r"(?<![a-z0-9])" + re.escape(token.lower().strip(".-/")) + r"(?![a-z0-9])", q) is not None

    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9.\-/]*", claim)
    words = [t for t in tokens if not any(c.isdigit() for c in t) and len(t) >= 2 and t.lower() not in GENERIC]
    numbered = [t for t in tokens if any(c.isdigit() for c in t)]
    if contradicted:
        return bool(words) and sum(has(w) for w in words) * 2 >= len(words) or \
            (not words and all(has(t) for t in numbered) and bool(numbered))
    need = numbered or words
    return bool(need) and all(has(t) for t in need)


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """Ingest the documents; needs_review when there is nothing to read or nothing claimed."""
    docs = []
    for ref in inp.docs:
        try:
            docs.append(ctx.ingest(ref))
        except Exception as e:
            ctx.warn(f"document {ref.path or ref.url} could not be read: {type(e).__name__}")
    rows = [CertStatus(cert=c, status="not_found") for c in inp.claimed]
    if not docs:
        return Final(result=Result(certs=rows), status="needs_review", reason="no document could be read",
                     question="Please provide the data sheet or certificate documents for this product.")
    if not inp.claimed:
        return Final(result=Result(), status="needs_review", reason="no certification was claimed",
                     question="Which certifications or listings should be checked?")
    ctx.facts["doc_ids"] = [d.source_id for d in docs]
    return {}


def _prompt(inp: Input, docs: list[ingest.Document], ctx: RunContext) -> list[dict]:
    p = inp.product
    query = " ".join(inp.claimed + [p.model or "", p.manufacturer or "", "listed certified compliance standard"])
    budget = max(3000, (config.max_input_tokens() - PROMPT_RESERVE_TOKENS) // max(1, len(docs)))
    body = "\n\n".join(ingest.render_for_llm(d, ingest.select_units(d, query, budget), toc=True) for d in docs)
    product = {"description": p.description, "manufacturer": p.manufacturer, "model": p.model}
    miss = [d.title for d in docs if p.model and _id(p.model) not in _id(d.full_text())]
    note = ""
    if p.model and len(miss) == len(docs):
        note = (f"\nNote (computed): the model number {p.model!r} is not printed in any document; the documents "
                "may describe a different product.")
    user = (f"Product: {product}\nClaimed certifications (one verdict each, in this order): {inp.claimed}{note}\n\n"
            f"{body}\n\nReturn JSON for CertExtraction.")
    return [{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}]


def _locate(docs: list[ingest.Document], v: CertVerdict) -> tuple[ingest.Document, ingest.Unit] | None:
    """The (document, unit) containing the quote: the named source and page first, then everywhere."""
    if not v.quote or len(normalize(v.quote)) < 6:
        return None
    ordered = sorted(docs, key=lambda d: 0 if d.source_id == v.source_id else 1)
    for d in ordered:
        units = sorted(d.units, key=lambda u: 0 if v.page is not None and u.locator.get("page") == v.page else 1)
        for u in units:
            if quote_matches(v.quote, u.text)[0]:
                return d, u
    return None


def run(inp: Input, ctx: RunContext) -> Final:
    """One model call; Python verifies each verdict against its quote and assembles the result."""
    docs = [ctx.documents[s] for s in ctx.facts.pop("doc_ids")]
    resp = ctx.llm(_prompt(inp, docs, ctx), result_model=CertExtraction, max_tokens=CALL_MAX_TOKENS)
    rows = [CertStatus(cert=c, status="not_found") for c in inp.claimed]
    if resp.parsed is None:
        return Final(result=Result(certs=rows), status="needs_review",
                     reason=f"the model gave no usable answer ({resp.finish_reason})",
                     question="The check could not be completed; please review the documents manually.")
    ex = resp.parsed
    if not ex.docs_cover_product:
        return Final(result=Result(certs=rows), status="needs_review",
                     reason="none of the documents appears to be about the product",
                     question="The documents do not seem to cover this product. Which data sheet or certificate "
                              "applies to it?")
    by_claim = {_id(v.cert): v for v in ex.verdicts}
    findings = []
    for row in rows:
        v = by_claim.get(_id(row.cert))
        if v is None or v.status == "not_found":
            continue
        hit = _locate(docs, v)
        if hit is None or not identifier_in(row.cert, v.quote or "", v.status == "contradicted"):
            ctx.warn(f"{row.cert!r}: the {v.status} verdict has no verifiable quote naming the certification; "
                     "reported as not_found")
            continue
        doc, unit = hit
        eid = ctx.add_evidence(doc.source_id, v.quote or "", unit.locator, doc.title)
        row.status, row.evidence_id = v.status, eid
        findings.append(ctx.finding(f"{row.cert}: {v.status}", [eid], 0.9, label=v.status))
    return Final(result=Result(certs=rows), findings=findings, confidence=0.85 if findings else 0.8)


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """A confirmed or contradicted row whose evidence does not verify falls back to not_found."""
    res = final.result
    if not isinstance(res, Result):
        return final
    ok = ctx.verified_evidence_ids()
    for row in res.certs:
        if row.evidence_id and row.evidence_id not in ok:
            row.status, row.evidence_id = "not_found", None
    return final
