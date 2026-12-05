"""Product equivalents finder (#9).

prepare (Python): ingest the local candidate data sheets; stop early when there is nothing to read and no web.
run (LLM, one call per data sheet, plus at most one web search and two page fetches when no local sheet gives an
    equivalent): the model reads a sheet and reports, per model printed in it, the value stated for each requirement
    with a verbatim quote and page. It never decides meets/falls_short for numbers.
Python: checks every model number and quote against the source, compares numbers with unit conversion (compare.py),
    derives the overall judgement, registers evidence and findings.
postprocess: drops alternatives or statuses that rest on evidence the grounding validator cannot verify.
"""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from pydantic import BaseModel, Field

from kaya.engine import config, ingest, webtools
from kaya.engine.context import Final, RunContext
from kaya.engine.grounding import normalize, quote_matches
from kaya.engine.profile import OfflineMode
from kaya.schemas import DocumentRef, SpecRequirement
from kaya.specialists.product_equivalents_finder.compare import (compare, is_numeric_requirement, margin,
                                                                 parse_number, resolve_found)
from kaya.specialists.product_equivalents_finder.models import Alternative, Input, RequirementCheck, Result

MAX_PRODUCTS_PER_DOC = 8
MAX_WEB_FETCH = 2
PARALLEL_CALLS = 3
CALL_MAX_TOKENS = 12000
PROMPT_RESERVE_TOKENS = 3000
NOT_A_PRODUCT_TEXT = {"submittal", "documentation", "warranty", "installation", "testing"}


class FoundValue(BaseModel):
    """What the sheet states for one requirement, for one model or for several."""

    req_id: str = Field(description="Requirement id exactly as given")
    applies_to: list[str] = Field(default_factory=list, description="Model numbers (as listed in products) this "
                                  "value holds for; empty or ['all'] when it holds for every listed model")
    found_value: str | None = Field(default=None, description="Number or short word value as printed, no unit")
    found_unit: str | None = Field(default=None, description="Unit as printed")
    verdict: Literal["meets", "falls_short", "unknown"] = Field(default="unknown", description="Only for text "
                                                               "requirements; leave unknown for numeric ones")
    page: int | None = Field(default=None, description="Page number of the quote")
    quote: str | None = Field(default=None, description="Verbatim fragment containing the value")


class FoundProduct(BaseModel):
    """One model printed in the sheet."""

    manufacturer: str | None = Field(default=None, description="Manufacturer as printed")
    model: str = Field(description="Model number exactly as printed")
    model_page: int | None = Field(default=None, description="Page where the model is printed")
    model_quote: str = Field(description="Verbatim fragment (at most 200 characters) that contains the model number")


class DocExtraction(BaseModel):
    """Everything read from one sheet."""

    matches_category: bool = Field(description="True when the sheet describes the specified kind of product")
    product_type: str | None = Field(default=None, description="What kind of product the sheet describes")
    products: list[FoundProduct] = Field(default_factory=list)
    values: list[FoundValue] = Field(default_factory=list, description="One entry per requirement and distinct "
                                     "value; a value shared by several models is given once")


def _req_brief(r: SpecRequirement) -> dict:
    return {"req_id": r.req_id, "parameter": r.parameter, "required": (r.text if r.value is None else
            f"{r.comparator} {r.value}{' to ' + r.value_max if r.value_max else ''} {r.unit or ''}".strip()),
            "kind": "numeric" if is_numeric_requirement(r.comparator, r.value) else "text",
            "text": r.text[:300]}


def _norm_id(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """Ingest local candidates; return needs_review when there is nothing to examine."""
    docs = []
    for ref in inp.candidates or []:
        try:
            docs.append(ctx.ingest(ref))
        except Exception as e:  # an unreadable candidate must not sink the run
            ctx.warn(f"candidate {ref.path or ref.url} could not be read: {type(e).__name__}")
    if not inp.requirements:
        return Final(result=Result(), status="needs_review", reason="no requirements were given",
                     question="Which requirements must an equivalent product meet?")
    web_ok = inp.use_web and ctx.profile != "private"
    if not docs and not web_ok:
        return Final(result=Result(), status="not_found",
                     reason="no local data sheets were given and web search is off or unavailable")
    ctx.facts["local_doc_ids"] = [d.source_id for d in docs]
    ctx.facts["paths"] = {d.source_id: ref for d, ref in zip(docs, inp.candidates or [])}
    return {}


def _prompt(inp: Input, doc: ingest.Document, ctx: RunContext) -> list[dict]:
    reqs = [_req_brief(r) for r in inp.requirements]
    query = " ".join([inp.specified.category] + [str(r.get("parameter") or "") for r in reqs])
    budget = max(4000, config.max_input_tokens() - PROMPT_RESERVE_TOKENS - ingest.estimate_tokens(str(reqs)))
    body = ingest.render_for_llm(doc, ingest.select_units(doc, query, budget), toc=True)
    user = (f"Specified product category: {inp.specified.category}\n"
            f"Requirements (JSON):\n{json.dumps(reqs, ensure_ascii=False)}\n\n{body}\n\n"
            "Read the document above. List every model it describes (at most "
            f"{MAX_PRODUCTS_PER_DOC}) in `products`. In `values` give, for each requirement id, the value the "
            "document states, with page and verbatim quote; one entry when the value is the same for several "
            "models (applies_to empty), separate entries when it differs per model. Keep the answer compact: no "
            "entry for a requirement the document does not address. Return JSON for DocExtraction.")
    return [{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}]


def _extract(inp: Input, doc: ingest.Document, ctx: RunContext) -> DocExtraction | None:
    resp = ctx.llm(_prompt(inp, doc, ctx), result_model=DocExtraction, max_tokens=CALL_MAX_TOKENS)
    if resp.parsed is None:
        ctx.warn(f"no usable answer for {doc.title} ({resp.finish_reason})")
    return resp.parsed


def _locate(doc: ingest.Document, quote: str | None, page: int | None) -> ingest.Unit | None:
    """The unit of the document that contains the quote (the named page first), else None."""
    if not quote or len(normalize(quote)) < 3:
        return None
    ordered = sorted(doc.units, key=lambda u: 0 if page is not None and u.locator.get("page") == page else 1)
    for u in ordered:
        if quote_matches(quote, u.text)[0]:
            return u
    return None


def _numbers_in(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", text)}


def _check_requirement(req: SpecRequirement, fv: FoundValue | None, doc: ingest.Document,
                       ctx: RunContext) -> RequirementCheck:
    """Status for one requirement: numbers by Python, text by the model's verdict; both need a verified quote."""
    unknown = RequirementCheck(req_id=req.req_id, status="unknown")
    if fv is None or not fv.quote:
        return unknown
    unit = _locate(doc, fv.quote, fv.page)
    if unit is None:
        ctx.warn(f"{req.req_id}: quote not found in {doc.title}; status set to unknown")
        return unknown
    shown = " ".join(x for x in (fv.found_value, fv.found_unit) if x) or None
    if is_numeric_requirement(req.comparator, req.value):
        value, found_unit = resolve_found(req.unit, fv.found_value, fv.found_unit, fv.quote)
        num = parse_number(value)
        if num is None or not any(abs(num - float(n)) < 1e-9 for n in _numbers_in(fv.quote)):
            return unknown  # the reported number must be printed in the quote
        shown = " ".join(x for x in (value, found_unit) if x)
        status = compare(req.comparator, req.value, req.unit, req.value_max, value, found_unit)
    else:
        status = fv.verdict
    ev = ctx.add_evidence(doc.source_id, fv.quote, unit.locator, doc.title)
    return RequirementCheck(req_id=req.req_id, status=status, value_found=shown, evidence_id=ev)


def overall(checks: list[RequirementCheck], reqs: list[SpecRequirement]) -> str:
    """equivalent: nothing short or unknown; not_equivalent: a mandatory requirement falls short; else partial."""
    mandatory = {r.req_id for r in reqs if r.mandatory}
    short_m = any(c.status == "falls_short" and c.req_id in mandatory for c in checks)
    if short_m:
        return "not_equivalent"
    if all(c.status == "meets" for c in checks) and checks:
        return "equivalent"
    return "partial"


def _line_with(text: str, model: str) -> str:
    """A short verbatim line of the unit text that contains the model number."""
    for line in re.split(r"(?<=[.!?])\s+|\n", text):
        if _norm_id(model) in _norm_id(line):
            return line.strip()[:200]
    return model


def _values_for(model: str, ex: DocExtraction) -> dict[str, FoundValue]:
    """The value entries that apply to one model (an entry naming the model beats a shared one)."""
    out: dict[str, FoundValue] = {}
    for fv in ex.values:
        names = [_norm_id(m) for m in fv.applies_to]
        shared = not names or "all" in names
        if shared and fv.req_id not in out:
            out[fv.req_id] = fv
    for fv in ex.values:
        if _norm_id(model) in [_norm_id(m) for m in fv.applies_to]:
            out[fv.req_id] = fv
    return out


def _assemble_doc(inp: Input, doc: ingest.Document, ex: DocExtraction, ref: DocumentRef, ctx: RunContext,
                  ) -> list[tuple[Alternative, list[str], str]]:
    """Alternatives (with model evidence id and claim) from one extraction; unverifiable models are dropped."""
    out, seen = [], set()
    spec_id = (_norm_id(inp.specified.manufacturer), _norm_id(inp.specified.model))
    text_norm = normalize(doc.full_text())
    for p in ex.products[:MAX_PRODUCTS_PER_DOC]:
        unit = _locate(doc, p.model_quote, p.model_page)
        if unit is None or _norm_id(p.model) not in _norm_id(unit.text):
            ctx.warn(f"model {p.model!r} is not printed in {doc.title}; dropped")
            continue
        if inp.specified.model and (_norm_id(p.manufacturer), _norm_id(p.model)) == spec_id:
            continue  # the specified product itself is not an alternative
        if (src := (doc.source_id, _norm_id(p.model))) in seen:
            continue  # the same model listed twice
        seen.add(src)
        quote = p.model_quote if _norm_id(p.model) in _norm_id(p.model_quote) else _line_with(unit.text, p.model)
        mid = ctx.add_evidence(doc.source_id, quote, unit.locator, doc.title)
        by_req = _values_for(p.model, ex)
        checks = [_check_requirement(r, by_req.get(r.req_id), doc, ctx) for r in inp.requirements]
        maker = p.manufacturer if p.manufacturer and normalize(p.manufacturer) in text_norm else None
        alt = Alternative(manufacturer=maker or "not stated in source", model=p.model.strip(), source=ref,
                          per_requirement=checks, overall=overall(checks, inp.requirements))
        out.append((alt, [mid] + [c.evidence_id for c in checks if c.evidence_id], quote))
    return out


def _web_docs(inp: Input, ctx: RunContext) -> list[ingest.Document]:
    """One search and up to two page fetches; every failure is a warning (web is a bonus)."""
    nums = [f"{r.value} {r.unit or ''}".strip() for r in inp.requirements if r.value and r.category == "rating"][:2]
    who = f"{inp.specified.manufacturer} " if inp.specified.manufacturer else ""
    query = f"{inp.specified.category} {' '.join(nums)} equivalent to {who}{inp.specified.model or ''} data sheet".strip()
    try:
        results = webtools.web_search(query, 6, ctx)
    except OfflineMode:
        ctx.warn("web search is not available in this profile (not_run)")
        return []
    except Exception as e:
        ctx.warn(f"web search failed: {type(e).__name__}")
        return []
    ranked = sorted(results, key=lambda r: 0 if ("pdf" in r.get("url", "").lower()
                                                 or "data" in (r.get("title", "") + r.get("url", "")).lower()) else 1)
    docs = []
    for r in ranked:
        if len(docs) >= MAX_WEB_FETCH:
            break
        try:
            docs.append(webtools.web_fetch(r["url"], ctx))
        except Exception as e:
            ctx.warn(f"could not fetch {r.get('url')}: {type(e).__name__}")
    return docs


def run(inp: Input, ctx: RunContext) -> Final:
    """Read every local sheet (and, if nothing fits, a few web pages); assemble alternatives and findings."""
    local = [ctx.documents[s] for s in ctx.facts.pop("local_doc_ids")]
    paths = ctx.facts.pop("paths")
    pairs: list[tuple[ingest.Document, DocumentRef]] = [(d, paths[d.source_id]) for d in local]
    workers = 1 if ctx.profile == "private" else max(1, min(PARALLEL_CALLS, len(pairs)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        extracted = list(pool.map(lambda dr: _extract(inp, dr[0], ctx), pairs))
    found: list[tuple[Alternative, list[str], str]] = []
    category_misses = 0
    failed = 0
    for (doc, ref), ex in zip(pairs, extracted):
        if ex is None:
            failed += 1
        elif not ex.matches_category:
            category_misses += 1
        else:
            found += _assemble_doc(inp, doc, ex, ref, ctx)
    in_category = len(pairs) - failed - category_misses
    if pairs and category_misses and in_category == 0:
        # candidates were given and every readable one is out of category: not_found, no web step
        return _finish(inp, found, category_misses, failed, len(pairs), ctx)
    if inp.use_web and ctx.profile != "private" and in_category == 0:  # no local sheet in category: use the web
        for doc in _web_docs(inp, ctx):
            ref = DocumentRef(url=doc.meta.get("url"), source_id=doc.source_id, title=doc.title)
            ex = _extract(inp, doc, ctx)
            if ex is not None and ex.matches_category:
                found += _assemble_doc(inp, doc, ex, ref, ctx)
    return _finish(inp, found, category_misses, failed, len(pairs), ctx)


def _rank(item: tuple[Alternative, list[str], str]) -> tuple:
    alt = item[0]
    order = {"equivalent": 0, "partial": 1, "not_equivalent": 2}[alt.overall]
    return (order, -sum(c.status == "meets" for c in alt.per_requirement))


FAR_OFF = 2.0  # a shortfall counts as "impossible" when the best known value is this many times off the requirement


def _unachievable(inp: Input, found: list) -> list[str]:
    """Mandatory numeric min/max requirements that no candidate meets, where at least one candidate has a known value
    that falls short and the best known value misses by FAR_OFF or more. Unknown values are ignored."""
    out = []
    for r in inp.requirements:
        if not (r.mandatory and r.comparator in ("min", "max") and is_numeric_requirement(r.comparator, r.value)):
            continue
        ratios, met = [], False
        for alt, _, _ in found:
            c = next((c for c in alt.per_requirement if c.req_id == r.req_id), None)
            if c is None:
                continue
            if c.status == "meets":
                met = True
            elif c.status == "falls_short" and c.value_found:
                fv, _, fu = c.value_found.partition(" ")
                m = margin(r.value, r.unit, fv, fu or None)
                if m is not None:
                    ratios.append(m)
        if met or not ratios:
            continue
        if r.comparator == "min" and max(ratios) <= 1 / FAR_OFF or r.comparator == "max" and min(ratios) >= FAR_OFF:
            out.append(r.req_id)
    return out


def _finish(inp: Input, found: list, category_misses: int, failed: int, n_docs: int, ctx: RunContext) -> Final:
    found = sorted(found, key=_rank)[:max(1, inp.k)]
    ctx.facts["alt_evidence"] = {}
    findings = []
    for alt, eids, _quote in found:
        n = {s: sum(c.status == s for c in alt.per_requirement) for s in ("meets", "falls_short", "unknown")}
        known = sum(n.values()) - n["unknown"]
        conf = 0.9 if n["unknown"] == 0 else max(0.5, 0.9 - 0.4 * n["unknown"] / max(1, sum(n.values())))
        f = ctx.finding(f"{alt.manufacturer} {alt.model}: {alt.overall} ({n['meets']} meet, {n['falls_short']} fall "
                        f"short, {n['unknown']} unknown of {known + n['unknown']} requirements; comparison computed)",
                        eids, conf, label=alt.overall, entities=[alt.model])
        findings.append(f)
    result = Result(alternatives=[a for a, _, _ in found])
    if not found:
        if category_misses and category_misses == n_docs - failed:
            return Final(result=result, status="not_found",
                         reason=f"none of the {category_misses} documents describes a '{inp.specified.category}' "
                                "product data sheet")
        return Final(result=result, status="not_found", reason="no product model could be verified in any source",
                     question=None)
    common = _unachievable(inp, found)
    if common:
        return Final(result=result, findings=findings, status="needs_review",
                     reason="requirement(s) " + ", ".join(common) + " is not met by any candidate and the best known value is far off; the "
                            "requirement may be unachievable as written",
                     question="No candidate meets " + ", ".join(common) +
                              ". Should the requirement be relaxed or should other manufacturers be searched?")
    if failed:
        ctx.warn(f"{failed} of {n_docs} data sheets could not be processed")
    return Final(result=result, findings=findings)


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """Null evidence ids and downgrade statuses whose evidence does not verify; drop unverified alternatives."""
    res = final.result
    if not isinstance(res, Result) or not res.alternatives:
        return final
    ok = ctx.verified_evidence_ids()
    keep, keep_f = [], []
    # findings were created in the same order as the alternatives, so pair them by position, not by model alone
    paired = list(zip(res.alternatives, final.findings)) if len(res.alternatives) == len(final.findings) else []
    for alt, f in paired:
        for c in alt.per_requirement:
            if c.evidence_id and c.evidence_id not in ok:
                c.status, c.evidence_id, c.value_found = "unknown", None, None
        alt.overall = overall(alt.per_requirement, inp.requirements)
        if not any(e in ok for e in f.evidence_ids[:1]):
            continue  # the model number itself is not verifiable
        keep.append(alt)
        keep_f.append(f)
    res.alternatives = keep
    final.findings = keep_f
    if not keep and final.status is None:
        final.status, final.reason = "not_found", "no model number could be verified in a source"
    return final
