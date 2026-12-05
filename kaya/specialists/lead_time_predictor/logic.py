"""Glue between the engine hooks and the deterministic core for #5: category resolution and the outcome
(status, result dict, evidence specs, findings) built only from reference rows."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

from kaya.specialists.lead_time_predictor import core

MAX_EVIDENCE = 8


@dataclass
class EvSpec:
    """A reference-row quote to turn into an Evidence entry (row is 1-based, header excluded)."""

    row: int
    quote: str
    url: str


@dataclass
class Outcome:
    """What postprocess needs: status, result, evidence specs and findings that point at them by index."""

    status: str
    result: dict
    evidence: list[EvSpec] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)
    question: str | None = None
    warnings: list[str] = field(default_factory=list)


def pick_family(input_category: str | None, llm_category: str | None, description: str,
                available: Sequence[str]) -> str | None:
    """Family from the caller's category, else the model's mapping, else keywords in the item description."""
    for label in (input_category, llm_category, description):
        fam = core.resolve_family(label, available)
        if fam:
            return fam
    return None


def drivers_for(rng: core.Range, region: str) -> list[str]:
    """Plain-language drivers derived from the rows (no numbers beyond those in the rows)."""
    kinds = sorted({r.kind for r in rng.rows})
    out = [f"Based on {len(rng.rows)} reference rows from {len({r.source_url for r in rng.rows})} sources "
           f"(kinds: {', '.join(kinds)})."]
    if rng.widened:
        out.append("Sources disagree by more than 30%, so the P10-P90 range was widened by 15%.")
    if "survey_average" not in kinds:
        out.append("No survey average is available; P50 is the median of the other rows, which are less reliable.")
    if region.strip().upper() not in {"US", "USA", "UNITED STATES"}:
        out.append(f"Reference data describe the US and global market, not specifically {region}.")
    return out


def compute(inp: dict, rows: Sequence[Any], llm_category: str | None) -> Outcome:
    """Build the outcome for one request from the (possibly source-excluded) reference rows."""
    avail = core.families_in(rows)
    desc = (inp.get("item") or {}).get("description", "")
    fam = pick_family(inp.get("category"), llm_category, desc, avail)
    if fam is None:
        return Outcome("not_found", {"category": None, "data_points_used": 0,
                                     "method": "No reference category matches the item."},
                       question=f"Which equipment category is this item? Reference data cover: {', '.join(avail) or 'none'}.")
    rng = core.build_range(core.rows_in_family(rows, fam))
    n = len(core.rows_in_family(rows, fam))
    if rng is None:
        return Outcome("needs_review", {"category": fam, "data_points_used": n,
                                        "method": f"Fewer than {core.MIN_ROWS} reference rows for this category."},
                       question=f"Only {n} reference row(s) exist for {fam}. Can a person supply a recent lead-time source?")
    shown = rng.rows[:MAX_EVIDENCE]
    ev = [EvSpec(r.row, r.quote, r.source_url) for r in shown]
    claim = (f"Lead time for {fam}: P10 {rng.p10} weeks, P50 {rng.p50} weeks, P90 {rng.p90} weeks "
             f"from {len(rng.rows)} reference rows.")
    conf = 0.85 if any(r.kind == "survey_average" for r in rng.rows) else 0.72
    result = {"category": fam, "p10_weeks": rng.p10, "p50_weeks": rng.p50, "p90_weeks": rng.p90,
              "drivers": drivers_for(rng, inp.get("region", "US")), "data_points_used": len(rng.rows),
              "as_of": rng.as_of, "method": rng.method}
    finding = {"claim": claim, "label": fam, "confidence": conf, "evidence": list(range(len(ev)))}
    return Outcome("ok", result, ev, [finding])
