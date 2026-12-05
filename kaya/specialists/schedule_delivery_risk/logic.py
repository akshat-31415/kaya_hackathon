"""Glue between the engine hooks and the CPM core for #24: build the result, evidence specs and findings.

Every number comes from `core`; the model only supplies `actions` text per item_key.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from kaya.specialists.schedule_delivery_risk import core

MAX_ITEMS = 25  # items listed in the result (all positive-impact items always fit; the rest is cut by rank)


@dataclass
class EvSpec:
    """A schedule-row quote (row is the 1-based data row, header excluded)."""

    row: int
    quote: str


@dataclass
class Outcome:
    """Status, result dict, schedule evidence specs, findings (evidence by index) and warnings."""

    status: str
    result: dict
    evidence: list[EvSpec] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)
    question: str | None = None
    warnings: list[str] = field(default_factory=list)
    risks: list[core.ItemRisk] = field(default_factory=list)


def analyse(inp: dict, schedule_text: str) -> Outcome:
    """Run CPM and rank delivery risk; ScheduleError becomes needs_review with the reason."""
    try:
        acts = core.parse_schedule(schedule_text)
        exp = core.expected_dates(inp.get("pos", []), inp.get("updates"))
        by_item = {a.item_key: a for a in acts if a.item_key}
        known = {k: v for k, v in exp.items() if k in by_item}
        warnings = [f"PO item {k} has no schedule activity and was not assessed" for k in sorted(set(exp) - set(known))]
        risks, joint, base = core.assess(acts, inp["project_start"], inp["milestones"], {k: v[0] for k, v in known.items()})
    except (core.ScheduleError, ValueError) as exc:
        return Outcome("needs_review", {"at_risk": [], "milestone_impacts": []},
                       question=f"The schedule cannot be analysed: {exc}. Can a person correct it?",
                       warnings=[str(exc)])
    rows_by_id = {a.activity_id: a for a in acts}
    out_items: list[dict] = []
    ev: list[EvSpec] = []
    findings: list[dict] = []
    for rank, r in enumerate(risks[:MAX_ITEMS], start=1):
        act = rows_by_id[r.activity_id]
        _, po, line = known[r.item_key]
        ev.append(EvSpec(act.row, act.name))
        out_items.append({"item_key": r.item_key, "activity_id": r.activity_id, "need_date": r.need_date,
                          "expected_date": r.expected_date, "delay_days": r.delay_days,
                          "total_float_days": r.total_float, "critical": r.critical,
                          "milestone_impact_days": r.impact_days, "rank": rank, "actions": [], "evidence_ids": []})
        findings.append({"claim": (f"{r.item_key} (activity {r.activity_id}, PO {po} line {line}) is {r.delay_days} days "
                                   f"later than its need date {r.need_date}; total float {r.total_float} days; "
                                   f"milestone impact {r.impact_days} days."),
                         "label": "critical" if r.impact_days > 0 else "delayed", "confidence": 0.9,
                         "evidence": [len(ev) - 1], "rank": rank})
    mi = [{"activity_id": m, "impact_days": float(d)} for m, d in joint.items()]
    status = "ok"
    q = None
    if not risks:
        warnings.append("No PO is later than its need date.")
    return Outcome(status, {"at_risk": out_items, "milestone_impacts": mi}, ev, findings, q, warnings, risks)
