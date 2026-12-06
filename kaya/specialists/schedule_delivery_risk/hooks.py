"""#24 schedule_delivery_risk. Python parses the schedule, runs CPM (forward and backward pass, total float,
milestone impact), ranks late items and builds the whole result. The model reads PO notes and writes the actions per
item; any action that contains a number or date not given in the facts is dropped."""
from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel, Field

from kaya.engine import ingest
from kaya.engine.context import Final, RunContext
from kaya.specialists.schedule_delivery_risk import logic
from kaya.specialists.schedule_delivery_risk.models import Input

TOP_FOR_ACTIONS = 10
_NUM = re.compile(r"\d+(?:[.,]\d+)*")


class ItemActions(BaseModel):
    """Actions for one at-risk item."""

    item_key: str = Field(description="The item_key exactly as given")
    actions: list[str] = Field(description="One to three short, concrete actions for the buyer")


class ActionPlan(BaseModel):
    """Actions for the listed items."""

    items: list[ItemActions] = Field(default_factory=list)


def _facts(inp: Input, out: logic.Outcome) -> dict[str, str]:
    """Per item: the text block shown to the model (also the pool of numbers its actions may use)."""
    notes = {ln.item_key: (po.po_number, po.vendor.name, ln.description) for po in inp.pos for ln in po.lines}
    facts = {}
    for r in out.risks[:TOP_FOR_ACTIONS]:
        po, vendor, desc = notes.get(r.item_key, ("", "", ""))
        facts[r.item_key] = (f"item_key={r.item_key}; activity={r.activity_id}; PO={po}; vendor={vendor}; "
                             f"need_date={r.need_date}; expected_date={r.expected_date}; delay_days={r.delay_days}; "
                             f"total_float_days={r.total_float}; critical={r.critical}; "
                             f"milestone_impact_days={r.impact_days}; PO line text: {desc}")
    return facts


def _clean(actions: list[str], fact: str) -> list[str]:
    """Keep only actions whose numbers all occur in the facts (compute, don't generate)."""
    allowed = set(_NUM.findall(fact))
    return [a.strip() for a in actions if a.strip() and set(_NUM.findall(a)) <= allowed][:3]


def run(inp: Input, ctx: RunContext) -> Final:
    """CPM in Python, then one model call for the actions."""
    doc = ctx.ingest(inp.schedule)
    text = ingest.resolve_path(inp.schedule, ctx.base_dir).read_text(encoding="utf-8-sig")
    out = logic.analyse(inp.model_dump(mode="json"), text)
    if out.status != "ok":
        return Final(result=out.result, status=out.status, reason=out.warnings[0] if out.warnings else None,
                     question=out.question)
    facts = _facts(inp, out)
    if facts:
        user = ("Late items (all numbers below were computed by the engine; do not change or add numbers):\n"
                + "\n".join(f"- {t}" for t in facts.values())
                + "\n\nFor each item write one to three concrete actions for the buyer. Use the PO line text "
                  "(supplier notes) where it explains the delay. Do not include any number or date that is not "
                  "in the item's line.")
        resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}],
                       result_model=ActionPlan, effort="low")
        if resp.parsed is None:
            ctx.warn("action writing returned no usable answer; actions left empty")
        else:
            by = {i.item_key: i.actions for i in resp.parsed.items}
            for item in out.result["at_risk"]:
                item["actions"] = _clean(by.get(item["item_key"], []), facts.get(item["item_key"], ""))
    findings = []
    for item, spec, f in zip(out.result["at_risk"], out.evidence, out.findings):
        ev = ctx.add_evidence(doc.source_id, spec.quote, {"row": spec.row}, doc.title)
        item["evidence_ids"] = [ev]
        findings.append(ctx.finding(f["claim"], [ev], f["confidence"], label=f["label"]))
    return Final(result=out.result, findings=findings, warnings=out.warnings,
                 confidence=None if findings else 0.85)


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """Drop evidence ids in the result that grounding cannot verify (quotes are schedule cells, so none expected)."""
    if not isinstance(final.result, dict):
        return final
    ok = ctx.verified_evidence_ids()
    for item in final.result.get("at_risk", []):
        item["evidence_ids"] = [e for e in item.get("evidence_ids", []) if e in ok]
    return final
