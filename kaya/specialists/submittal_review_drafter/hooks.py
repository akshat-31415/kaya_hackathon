"""Submittal review drafter (#22).

prepare (Python): the stamp comes from `rules.stamp_for` (never from the model); every deviating or missing item gets a
    comment. The input compliance result is registered as a citable text source (one line per item).
run (LLM, one cheap call): the model words one comment per deviating or missing item for the submitting contractor.
postprocess (Python): a model comment is kept only if it covers a real req_id and contains no numbers beyond the
    item's own; every other item gets the deterministic template comment, so no item is ever left uncommented.
"""
from __future__ import annotations

import hashlib

from pydantic import BaseModel, Field

from kaya.engine import ingest
from kaya.engine.context import Final, RunContext
from kaya.specialists.submittal_review_drafter import rules
from kaya.specialists.submittal_review_drafter.models import Input, Result, ReviewComment

CONFIDENCE = 0.9
TASK = (
    "Write one short review comment (1-2 sentences) per item below, addressed to the submitting contractor. State what "
    "the specification requires and what the submittal shows or lacks, using only the values given. Do not add numbers, "
    "names or standards that are not in the item. Say what to do next. Return JSON: {\"comments\": [{\"req_id\": ..., "
    "\"comment\": ...}]} with exactly one entry per req_id."
)


class CommentBatch(BaseModel):
    """Model-written comments."""

    comments: list[ReviewComment] = Field(default_factory=list)


def _line(item) -> str:
    parts = [f"{item.req_id}", item.status]
    for k in ("section_ref", "parameter"):
        if getattr(item, k):
            parts.append(f"{k}: {getattr(item, k)}")
    parts += [f"spec: {item.spec_value}" if item.spec_value else "", f"submitted: {item.submitted_value}"
              if item.submitted_value else "", f"note: {item.note}" if item.note else ""]
    if item.mandatory is not None:
        parts.append(f"mandatory: {str(item.mandatory).lower()}")
    return " | ".join(p for p in parts if p)


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """Stamp by rule; register the compliance result as a citable source."""
    comp = inp.compliance
    items = comp.items
    if not items and not comp.wrong_product:
        return Final(result=Result(stamp="approved", comments=[]), status="needs_review",
                     reason="the compliance result has no items to review",
                     question="Run submittal_compliance first: it returned no requirement items.")
    stamp = rules.stamp_for(items, comp.wrong_product)
    lines = [_line(i) for i in items]
    c = comp.counts
    lines.append(f"counts: complies={c.complies} deviates={c.deviates} missing={c.missing} "
                 f"not_applicable={c.not_applicable} wrong_product={str(comp.wrong_product).lower()}")
    text = "\n".join(lines)
    sid = "doc_" + hashlib.sha1(text.encode()).hexdigest()[:12]
    doc = ingest.text_document(text, sid, "submittal_compliance result", "input:compliance")
    ctx.add_document(doc)
    ctx.facts.update({"stamp": stamp, "lines": dict(zip([i.req_id for i in items], lines)), "sid": sid,
                      "summary": lines[-1]})
    return {}


def run(inp: Input, ctx: RunContext) -> Final:
    """One model call for the comment wording (light role); Python assembles the answer."""
    comp = inp.compliance
    bad = [i for i in comp.items if i.status in ("deviates", "missing")]
    drafted: dict[str, str] = {}
    if bad:
        body = "\n".join("<item>" + _line(i) + "</item>" for i in bad)
        system = ctx.spec.prompt_text()
        resp = ctx.llm([{"role": "system", "content": system},
                        {"role": "user", "content": f"<review>\n{body}\n</review>\n\n{TASK}"}],
                       result_model=CommentBatch, role="light", effort="low")
        if resp.parsed is None:
            ctx.warn("the model returned no usable comments; template comments were used")
        else:
            drafted = {c.req_id: c.comment.strip() for c in resp.parsed.comments}
    return _assemble(inp, drafted, ctx)


def _assemble(inp: Input, drafted: dict[str, str], ctx: RunContext) -> Final:
    comp = inp.compliance
    doc = ctx.documents[ctx.facts["sid"]]
    stamp = ctx.facts["stamp"]
    comments: list[ReviewComment] = []
    findings = []
    used_template = 0
    for item in comp.items:
        if item.status not in ("deviates", "missing"):
            continue
        text = drafted.get(item.req_id)
        if not text or not rules.comment_is_safe(text, item):
            text = rules.template_comment(item)
            used_template += 1
        comments.append(ReviewComment(req_id=item.req_id, comment=text))
        ev = ctx.add_evidence(doc.source_id, ctx.facts["lines"][item.req_id], None, doc.title)
        findings.append(ctx.finding(f"{item.req_id} {item.status}: {text}", [ev], CONFIDENCE, label=item.status))
    if comp.wrong_product and not comments:
        comments.append(ReviewComment(req_id="GENERAL", comment="The submittal is for a different product category "
                                      "than the specification requires; submit the specified product."))
    ev = ctx.add_evidence(doc.source_id, ctx.facts["summary"], None, doc.title)
    findings.insert(0, ctx.finding(f"Stamp: {stamp}", [ev], CONFIDENCE, label=stamp))
    if used_template:
        ctx.warn(f"{used_template} comment(s) use the deterministic template instead of model wording")
    return Final(result=Result(stamp=stamp, comments=comments), findings=findings)
