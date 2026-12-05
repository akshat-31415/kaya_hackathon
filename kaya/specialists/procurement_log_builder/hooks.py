"""#4 procurement_log_builder. Python does all date math (order-by = need-by - lead time - review - shipping),
long-lead flags and status. Lead times come from the caller or from the reference table; the model only maps an item
to a reference category when the description keywords do not decide it."""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from kaya.engine import ingest
from kaya.engine.context import Final, RunContext
from kaya.lookups import leadtime
from kaya.specialists.lead_time_predictor import core as lt
from kaya.specialists.lead_time_predictor.logic import pick_family
from kaya.specialists.procurement_log_builder import logic
from kaya.specialists.procurement_log_builder.models import Input


class ItemCategory(BaseModel):
    """One item mapped to a reference category."""

    item_key: str = Field(description="The item_key exactly as given")
    category: str = Field(description="Exactly one of the listed categories, or 'none'")


class CategoryMap(BaseModel):
    """Categories for the listed items."""

    items: list[ItemCategory] = Field(default_factory=list)


def _map_categories(inp: Input, ctx: RunContext, available: list[str]) -> dict[str, str]:
    """Ask the model for items that have no supplied lead time and no keyword match."""
    given = {e.item_key for e in (inp.lead_times or [])}
    todo = [i for i in inp.items if i.item_key not in given
            and not pick_family(None, None, i.description, available)]
    if not todo or not available:
        return {}
    lines = "\n".join(f"- item_key={i.item_key}; description={i.description}" for i in todo)
    user = (f"Listed categories: {', '.join(available)}, none\n\nItems:\n{lines}\n\nMap each item to one listed "
            "category, or 'none' unless it clearly is that kind of equipment.")
    resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}],
                   result_model=CategoryMap, effort="low")
    if resp.parsed is None:
        ctx.warn("category mapping returned no usable answer")
        return {}
    return {i.item_key: i.category.strip().lower() for i in resp.parsed.items if i.category.strip().lower() in available}


def run(inp: Input, ctx: RunContext) -> Final:
    """Build the log in Python and cite the schedule rows and reference rows it used."""
    rows = leadtime.load_rows()
    cats = _map_categories(inp, ctx, lt.families_in(rows))
    text = None
    sdoc = None
    if inp.schedule is not None:
        sdoc = ctx.ingest(inp.schedule)
        text = ingest.resolve_path(inp.schedule, ctx.base_dir).read_text(encoding="utf-8-sig")
    today = (inp.today or date.today().isoformat())[:10]
    out = logic.compute(inp.model_dump(mode="json"), rows, text, today, cats)
    ref = ctx.ingest({"path": str(leadtime.default_path())}) if any(e.kind == "reference" for e in out.evidence) else None
    ids = []
    for e in out.evidence:
        if e.kind == "schedule" and sdoc is not None:
            ids.append(ctx.add_evidence(sdoc.source_id, e.quote, {"row": e.row}, sdoc.title))
        elif ref is not None:
            ids.append(ctx.add_evidence(ref.source_id, e.quote, {"row": e.row, "url": e.url}, ref.title))
        else:
            ids.append(None)
    # A finding must cite evidence, so rows built only from caller-supplied lead times get no finding.
    findings = [ctx.finding(f["claim"], [ids[i] for i in f["evidence"] if ids[i]], f["confidence"], label=f["label"])
                for f in out.findings if any(ids[i] for i in f["evidence"])]
    if out.status == "ok":
        # Every number is computed in Python; rows built from caller-supplied lead times have no document quote,
        # so the confidence is set here from the rows' own confidences rather than from verified evidence.
        conf = sum(f["confidence"] for f in out.findings) / len(out.findings) if out.findings else 0.9
        return Final(result=out.result, findings=findings, warnings=out.warnings, confidence=conf)
    return Final(result=out.result, findings=findings, status=out.status, reason="; ".join(out.warnings) or out.status,
                 question=out.question, warnings=out.warnings)
