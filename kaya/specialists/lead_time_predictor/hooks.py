"""#5 lead_time_predictor. The model only maps the item to a reference category (and only when the caller's category
and the description keywords do not already decide it); Python builds the P10/P50/P90 range from the reference rows
and cites each row's quote."""
from __future__ import annotations

from pydantic import BaseModel, Field

from kaya.engine.context import Final, RunContext
from kaya.lookups import leadtime
from kaya.specialists.lead_time_predictor import core, logic
from kaya.specialists.lead_time_predictor.models import Input


class CategoryChoice(BaseModel):
    """The model's mapping of an item to a reference category."""

    category: str = Field(description="Exactly one of the listed categories, or 'none'")
    reason: str = Field(default="", description="One short sentence")


def _ask_category(inp: Input, ctx: RunContext, available: list[str]) -> str | None:
    """One light-weight model call; its answer is trusted only if it names a listed category."""
    user = (f"Item description: {inp.item.description}\nManufacturer: {inp.item.manufacturer}\n"
            f"Model: {inp.item.model}\nCaller's category hint: {inp.category}\n"
            f"Listed categories: {', '.join(available)}, none\n\nWhich listed category is this item? "
            "Answer 'none' unless the item clearly is that kind of equipment.")
    resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}],
                   result_model=CategoryChoice, effort="low")
    if resp.parsed is None:
        ctx.warn("category mapping returned no usable answer")
        return None
    choice = resp.parsed.category.strip().lower()
    return choice if choice in available else None


def run(inp: Input, ctx: RunContext) -> Final:
    """Resolve the category, build the range in Python, cite the reference rows."""
    rows = leadtime.load_rows()
    available = core.families_in(rows)
    pre = logic.pick_family(inp.category, None, inp.item.description, available)
    llm_cat = None if pre else (_ask_category(inp, ctx, available) if available else None)
    out = logic.compute(inp.model_dump(mode="json"), rows, llm_cat)
    if out.status != "ok":
        return Final(result=out.result, status=out.status, reason=out.result.get("method"), question=out.question)
    doc = ctx.ingest({"path": str(leadtime.default_path())})
    ids = [ctx.add_evidence(doc.source_id, e.quote, {"row": e.row, "url": e.url}, doc.title) for e in out.evidence]
    findings = [ctx.finding(f["claim"], [ids[i] for i in f["evidence"]], f["confidence"], label=f["label"])
                for f in out.findings]
    return Final(result=out.result, findings=findings, warnings=out.warnings)
