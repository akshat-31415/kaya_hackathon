"""Spec requirements extractor (#1): the worked example of the specialist plug-in contract.

prepare (Python): ingest the spec, split it into numbered paragraphs (UFGS .SEC XML or PDF), drop paragraphs that
    cannot hold a requirement (reference lists, bare headings, empty placeholders), and stop early with
    needs_review when the document is not a spec section.
run (LLM, a few calls): send the paragraphs in batches under the input-token budget; the model returns, per
    paragraph, the requirements it states (parameter, value, unit, comparator, mandatory) plus a short verbatim
    fragment. It never writes the requirement text or the paragraph ref: those come from the parser.
postprocess (Python): every value must occur in its paragraph text (else it is dropped and the item flagged);
    evidence = the verbatim fragment (or the paragraph) at the paragraph's locator; one finding per requirement.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from pydantic import BaseModel, Field

from kaya.engine import config, ingest
from kaya.engine.context import Final, RunContext
from kaya.engine.grounding import normalize, quote_matches
from kaya.schemas import SpecRequirement
from kaya.specialists.spec_requirements_extractor.models import Input, Result

CATEGORIES = ["rating", "performance", "construction", "material", "dimension", "environmental", "standard",
              "testing", "submittal", "warranty", "installation", "documentation", "general"]
SKIP_TITLES = re.compile(r"^(references|related requirements|definitions|submittals)\b", re.I)
MAX_BATCHES = 6
PARALLEL_CALLS = 3


_UNIT_WORDS = (r"mm|millimeters?|inch(?:es)?|in\.|feet|foot|ft|meters?|m|percent|%|volts?|V|VAC|VDC|kV|amperes?|amps?|A|"
               r"kA|watts?|W|kW|kVA|MVA|hertz|Hz|degrees? [CF]|°[CF]|years?|months?|weeks?|days?|working days|"
               r"calendar days|hours?|minutes?|seconds?|cycles?|data points|ohms?|psi|MPa|kg|lb|pounds|AWG|dB|dBA|"
               r"gallons?|liters?|mils?|BIL|times")
_VALUE_RE = re.compile(r"(?<![\w.])(-?\d[\d,]*(?:\.\d+)?)(?:\s*-\s*|\s+)(" + _UNIT_WORDS + r")(?![\w])")


def value_hints(text: str) -> list[str]:
    """Numbers with units stated outside [bracketed editor options], e.g. '12 hours', '4.5 mm' (deterministic)."""
    outside = re.sub(r"\[[^\[\]]*\]", " ", text)
    outside = re.sub(r"\[[^\[\]]*\]", " ", outside)
    seen, out = set(), []
    for m in _VALUE_RE.finditer(outside):
        hint = f"{m.group(1)} {m.group(2)}"
        if hint not in seen:
            seen.add(hint)
            out.append(hint)
    return out


class ExtractedRequirement(BaseModel):
    """One requirement the model found in one paragraph."""

    ref: str = Field(description="The paragraph ref exactly as given in <para ref=...>")
    parameter: str = Field(description="Short name of what is required, e.g. 'minimum enclosure rating'")
    value: str | None = Field(default=None, description="The required value exactly as written in the paragraph, "
                              "without the unit (null for a purely textual requirement)")
    unit: str | None = Field(default=None, description="Unit as written, e.g. 'mm', 'percent', 'volts'")
    comparator: Literal["eq", "min", "max", "range", "text"] = Field(description="min for 'at least/minimum', max "
                                                                     "for 'not exceed/maximum', range for 'x to y'")
    value_max: str | None = Field(default=None, description="Upper value when comparator is range")
    category: str = Field(description="One of: " + ", ".join(CATEGORIES))
    mandatory: bool = Field(description="True for shall/must/provide statements; false for optional text")
    quote: str = Field(description="Short verbatim fragment of the paragraph that states the requirement")
    confidence: float = Field(description="0 to 1")


class ExtractionBatch(BaseModel):
    """Requirements found in one batch of paragraphs."""

    requirements: list[ExtractedRequirement] = Field(default_factory=list)


TASK = (
    "Extract the requirements stated in the paragraphs above. Rules:\n"
    "- One entry per distinct requirement; a paragraph may state several (one per value) or none.\n"
    "- `ref` must be one of the paragraph refs given. Copy `value` exactly as written (digits and words), never "
    "convert units or compute. When a paragraph gives the same value in two unit systems (e.g. metric then inch), "
    "report the first one.\n"
    "- Bracketed alternatives like [A][B] or blanks like [_____] are unselected editor options: report the "
    "requirement with value null, comparator text, unless one fixed value is stated outside the brackets (a value "
    "outside the brackets in the same paragraph is a fixed requirement: report it).\n"
    "- Each <para> may carry a `values` attribute listing every number-with-unit found in it by a parser. Account "
    "for each listed value: output one requirement per value (the same physical value given in two unit systems "
    "counts once), unless the value is clearly not a requirement.\n"
    "- Also output text requirements that state no value but require something specific (a standard, a type, a "
    "feature), with value null and comparator text.\n"
    "- Skip pure cross-references and editorial text that require nothing.\n"
    "Return JSON: {\"requirements\": [ ... ]}."
)


def _candidates(doc: ingest.Document) -> list[dict]:
    paras = ingest.spec_paragraphs(doc)
    out = []
    for p in paras:
        text = p["text"].strip()
        title = (p.get("title") or "").strip()
        if p.get("kind") == "paragraph" and SKIP_TITLES.match(title or text):
            continue
        body = text[len(title) + 1:].strip() if title and text.startswith(title) else text
        if len(re.sub(r"[\[\]_\s.,;:]", "", body)) < 8:
            continue
        out.append(p)
    return out


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """Ingest and split the spec; short-circuit with needs_review when it is not a spec section."""
    doc = ctx.ingest(inp.spec_doc)
    paras = _candidates(doc)
    number = doc.meta.get("section_number")
    if not number or len(paras) < 3:
        return Final(result=Result(section_number=number, section_title=doc.meta.get("section_title"),
                                   requirements=[]),
                     status="needs_review",
                     reason="the document is not a recognisable specification section (no SECTION number with "
                            "numbered PART/paragraph structure was found)",
                     question=f"'{doc.title}' does not look like a specification section. Which spec section "
                              "should requirements be extracted from?")
    if inp.focus:
        ranked = ingest.bm25_rank([p["text"] for p in paras], inp.focus)
        keep = {i for i, _ in ranked}
        if keep:
            paras = [p for i, p in enumerate(paras) if i in keep]
        else:
            ctx.warn(f"no paragraph matches the focus {inp.focus!r}; extracted from the whole section")
    ctx.facts["doc_source_id"] = doc.source_id
    ctx.facts["paragraphs"] = paras
    return {}


def _batches(paras: list[dict], budget: int) -> list[list[dict]]:
    batches, cur, used = [], [], 0
    for p in paras:
        cost = ingest.estimate_tokens(p["text"]) + 15
        if cur and used + cost > budget:
            batches.append(cur)
            cur, used = [], 0
        cur.append(p)
        used += cost
    if cur:
        batches.append(cur)
    return batches


def _render_para(p: dict) -> str:
    hints = value_hints(p["text"])
    attr = f' values="{"; ".join(hints)}"' if hints else ""
    return f'<para ref="{p["ref"]}"{attr}>{p["text"]}</para>'


def run(inp: Input, ctx: RunContext) -> Final:
    """Batched extraction calls; Python assembles requirements and evidence."""
    paras: list[dict] = ctx.facts.pop("paragraphs")
    sid: str = ctx.facts.pop("doc_source_id")
    doc = ctx.documents[sid]
    st = config.settings().get("spec_requirements_extractor", {})  # batch sizes live in config/settings.yaml
    budget = int(st["batch_tokens_private" if ctx.profile == "private" else "batch_tokens"])
    budget = min(budget, max(int(st["min_batch_tokens"]), config.max_input_tokens() - int(st["reserve_tokens"])))
    batches = _batches(paras, budget)
    skipped = 0
    if ctx.profile == "private":  # private path: at most private.max_llm_calls calls; later paragraphs are reported, not guessed
        cap = max(1, int(config.settings().get("private", {}).get("max_llm_calls", 2)))
        skipped = sum(len(b) for b in batches[cap:])
        batches = batches[:cap]
    elif len(batches) > MAX_BATCHES:  # keep the call count small: merge into at most MAX_BATCHES batches
        per = -(-len(paras) // MAX_BATCHES)
        batches = [paras[i:i + per] for i in range(0, len(paras), per)]
    by_ref = {p["ref"]: p for p in paras}
    system = ctx.spec.prompt_text()

    def extract(batch: list[dict]) -> tuple[list[ExtractedRequirement] | None, str | None]:
        body = "\n".join(_render_para(p) for p in batch)
        user = (f'<document source_id="{sid}" title="{doc.title}" section="{doc.meta.get("section_number")}">\n'
                f"{body}\n</document>\n\n{TASK}")
        if inp.focus:
            user += f"\nFocus on: {inp.focus}"
        resp = ctx.llm([{"role": "system", "content": system}, {"role": "user", "content": user}],
                       result_model=ExtractionBatch)
        return (resp.parsed.requirements if resp.parsed is not None else None), resp.finish_reason

    # batches are independent: run them in parallel in the cloud (the limiter still applies), one by one locally
    workers = 1 if ctx.profile == "private" else min(PARALLEL_CALLS, len(batches))
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(extract, batches))
    extracted: list[ExtractedRequirement] = []
    failed_batches = 0
    for batch, (items, finish) in zip(batches, results):
        if items is None:
            failed_batches += 1
            ctx.warn(f"one batch of {len(batch)} paragraphs returned no usable answer ({finish})")
            continue
        extracted += items
    final = _assemble(doc, by_ref, extracted, failed_batches, len(batches), ctx)
    if skipped:
        ctx.warn(f"private profile: {skipped} paragraphs were not processed (call budget); use the cloud profile for the rest")
        final.status, final.reason = "needs_review", f"{skipped} paragraphs were not processed in the private profile (call budget)"
        final.question = "The section is longer than the private profile processes in one run; run it with the cloud profile or split it."
    return final


def _value_in_text(value: str, text: str) -> bool:
    v = normalize(value).strip(" .")
    if not v:
        return False
    t = normalize(text)
    if v in t:
        return True
    nums = re.findall(r"\d+(?:[.,]\d+)*", v)
    return bool(nums) and all(re.search(r"(?<![\d.])" + re.escape(n) + r"(?![\d])", t) for n in nums)


def _quote_for(item: ExtractedRequirement, para: dict) -> str:
    text = para["text"]
    if item.quote and quote_matches(item.quote, text)[0] and len(item.quote) <= 500:
        return item.quote
    if len(text) <= 500:
        return text
    if item.value:
        i = normalize(text).find(normalize(item.value))
        if i >= 0:
            start = max(0, i - 200)
            return text[start:start + 450]
    return text[:500]


def _assemble(doc: ingest.Document, by_ref: dict, extracted: list[ExtractedRequirement], failed: int, total: int,
              ctx: RunContext) -> Final:
    number = doc.meta.get("section_number") or ""
    reqs: list[SpecRequirement] = []
    findings = []
    seen = set()
    for item in extracted:
        para = by_ref.get(item.ref.strip()) or by_ref.get(item.ref.strip().rstrip("."))
        if para is None:
            ctx.warn(f"model cited unknown paragraph ref {item.ref!r}; item dropped")
            continue
        conf = max(0.0, min(1.0, item.confidence))
        value, value_max = item.value, item.value_max
        if value is not None and not _value_in_text(value, para["text"]):
            ctx.warn(f"{para['ref']}: value {value!r} not found in the paragraph text; value removed")
            value, conf = None, min(conf, 0.3)
        if value_max is not None and not _value_in_text(value_max, para["text"]):
            value_max, conf = None, min(conf, 0.3)
        key = (para["ref"], normalize(item.parameter), normalize(value or ""))
        if key in seen:
            continue
        seen.add(key)
        ev = ctx.add_evidence(doc.source_id, _quote_for(item, para), para["locator"], doc.title)
        category = item.category if item.category in CATEGORIES else "general"
        req = SpecRequirement(req_id=f"R{len(reqs) + 1}", section_ref=f"{number} {para['ref']}".strip(),
                              text=para["text"], category=category, parameter=item.parameter.strip(), value=value,
                              unit=item.unit if value is not None else None,
                              comparator=item.comparator if value is not None or item.comparator == "text" else "text",
                              value_max=value_max, mandatory=item.mandatory, evidence_id=ev)
        reqs.append(req)
        shown = f" {req.comparator} {value}{' ' + req.unit if req.unit else ''}" if value else ""
        findings.append(ctx.finding(f"{req.section_ref}: {req.parameter}{shown}", [ev], conf, label=category))
    result = Result(section_number=number or None, section_title=doc.meta.get("section_title"), requirements=reqs)
    if failed:
        return Final(result=result, findings=findings, status="needs_review",
                     reason=f"{failed} of {total} paragraph batches returned no usable answer",
                     question="Some paragraphs could not be processed; please review the section manually.")
    if not reqs:
        return Final(result=result, findings=findings, status="needs_review",
                     reason="no requirements were extracted from the section",
                     question="No requirements were found; is this the right section and focus?")
    return Final(result=result, findings=findings)


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """Record a short summary in the run log (all checks already happen in _assemble)."""
    res = final.result
    n = len(res.requirements) if isinstance(res, Result) else 0
    ctx.log("summary", {"requirements": n, "status_hint": final.status})
    return final


