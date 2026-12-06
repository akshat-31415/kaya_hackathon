"""Deterministic core of #24 schedule_delivery_risk: schedule parsing, CPM, float and milestone impact.

All durations are working-agnostic calendar days from project start (day 0). Early start of an activity is the
max early finish of its predecessors; a delivery delay is modelled as a start-no-earlier-than constraint on the
activity that needs the item.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

import networkx as nx


class ScheduleError(ValueError):
    """The schedule cannot be analysed (cycle, unknown predecessor, bad row)."""


@dataclass
class Activity:
    """One schedule row."""

    activity_id: str
    name: str
    duration: int
    predecessors: list[str]
    item_key: str | None
    row: int  # 1-based data row, for evidence locators


@dataclass
class CPM:
    """CPM results per activity id, in days from project start."""

    es: dict[str, int]
    ef: dict[str, int]
    ls: dict[str, int]
    lf: dict[str, int]
    tf: dict[str, int]
    finish: int
    critical: set[str] = field(default_factory=set)


def parse_schedule(text: str) -> list[Activity]:
    """Parse the schedule CSV (activity_id,name,duration_days,predecessors,item_key).

    Predecessors are separated by ';', '|' or ','/whitespace inside the quoted cell.
    """
    reader = csv.DictReader(io.StringIO(text))
    need = {"activity_id", "duration_days", "predecessors"}
    if not reader.fieldnames or not need <= {f.strip() for f in reader.fieldnames}:
        raise ScheduleError("schedule CSV must have columns activity_id, name, duration_days, predecessors, item_key")
    out: list[Activity] = []
    seen: set[str] = set()
    for i, raw in enumerate(reader, start=1):
        d = {k.strip(): (v or "").strip() for k, v in raw.items() if k}
        aid = d.get("activity_id", "")
        if not aid or aid in seen:
            raise ScheduleError(f"row {i}: missing or duplicate activity_id {aid!r}")
        seen.add(aid)
        try:
            dur = int(round(float(d.get("duration_days") or 0)))
        except ValueError as exc:
            raise ScheduleError(f"row {i}: bad duration_days {d.get('duration_days')!r}") from exc
        preds = [p for p in re.split(r"[;|,\s]+", d.get("predecessors", "")) if p]
        out.append(Activity(aid, d.get("name", ""), max(dur, 0), preds, d.get("item_key") or None, i))
    return out


def build_graph(acts: list[Activity]) -> nx.DiGraph:
    """Precedence DAG; raises ScheduleError on unknown predecessors or cycles."""
    g = nx.DiGraph()
    ids = {a.activity_id for a in acts}
    for a in acts:
        g.add_node(a.activity_id)
    for a in acts:
        for p in a.predecessors:
            if p not in ids:
                raise ScheduleError(f"activity {a.activity_id} has unknown predecessor {p}")
            g.add_edge(p, a.activity_id)
    if not nx.is_directed_acyclic_graph(g):
        cyc = nx.find_cycle(g)
        raise ScheduleError("schedule has a dependency cycle: " + " -> ".join(u for u, _ in cyc))
    return g


def forward(acts: list[Activity], g: nx.DiGraph, delays: dict[str, int] | None = None) -> tuple[dict[str, int], dict[str, int]]:
    """Forward pass; `delays` maps activity id to a start-no-earlier-than offset (days)."""
    dur = {a.activity_id: a.duration for a in acts}
    es: dict[str, int] = {}
    ef: dict[str, int] = {}
    for n in nx.topological_sort(g):
        start = max((ef[p] for p in g.predecessors(n)), default=0)
        start = max(start, (delays or {}).get(n, 0))
        es[n], ef[n] = start, start + dur[n]
    return es, ef


def run_cpm(acts: list[Activity], milestones: list[str] | None = None) -> CPM:
    """Forward and backward pass with total float.

    The backward pass anchors every activity without successors at the project finish and every milestone at
    its own early finish, so float is measured against the milestone commitments.
    """
    g = build_graph(acts)
    ids = {a.activity_id for a in acts}
    for m in milestones or []:
        if m not in ids:
            raise ScheduleError(f"milestone {m} is not an activity of the schedule")
    dur = {a.activity_id: a.duration for a in acts}
    es, ef = forward(acts, g)
    finish = max(ef.values(), default=0)
    ls: dict[str, int] = {}
    lf: dict[str, int] = {}
    for n in reversed(list(nx.topological_sort(g))):
        succ = [ls[s] for s in g.successors(n)]
        bound = min(succ) if succ else finish
        if n in (milestones or []):
            bound = min(bound, ef[n])
        lf[n], ls[n] = bound, bound - dur[n]
    tf = {n: ls[n] - es[n] for n in es}
    return CPM(es, ef, ls, lf, tf, finish, {n for n, v in tf.items() if v <= 0})


def milestone_impacts(acts: list[Activity], base: CPM, milestones: list[str], delays: dict[str, int]) -> dict[str, int]:
    """Days each milestone's early finish moves when `delays` (activity id -> start offset) apply.

    Only delays that push an activity later than its base early start matter; impact is the propagated
    max(0, delay - float) and is never negative.
    """
    eff = {a: base.es[a] + d for a, d in delays.items() if d > 0}
    if not eff:
        return {m: 0 for m in milestones}
    _, ef = forward(acts, build_graph(acts), eff)
    return {m: max(0, ef[m] - base.ef[m]) for m in milestones}


def to_date(project_start: str, offset: int) -> str:
    """ISO date `offset` days after project_start."""
    return (date.fromisoformat(project_start[:10]) + timedelta(days=offset)).isoformat()


def day_offset(project_start: str, iso: str) -> int:
    """Days from project_start to an ISO date."""
    return (date.fromisoformat(iso[:10]) - date.fromisoformat(project_start[:10])).days


@dataclass
class ItemRisk:
    """Per-item risk numbers from `assess`."""

    item_key: str
    activity_id: str
    need_date: str
    expected_date: str
    delay_days: int
    total_float: int
    critical: bool
    impact_days: int
    po_number: str | None = None
    line: str | None = None


def assess(acts: list[Activity], project_start: str, milestones: list[str],
           expected: dict[str, str]) -> tuple[list[ItemRisk], dict[str, int], CPM]:
    """Rank delivery risk.

    `expected` maps item_key to expected delivery date (ISO). An item is late when its expected date is after the
    need date (project_start + early start of the activity that carries the item). Returns items with delay > 0
    sorted by milestone impact desc, delay desc, float asc, item_key; the joint milestone impacts with all
    delays applied; and the base CPM. An item's own impact is its standalone effect (max over milestones).
    """
    base = run_cpm(acts, milestones)
    by_item = {a.item_key: a for a in acts if a.item_key}
    risks: list[ItemRisk] = []
    delays: dict[str, int] = {}
    for key, exp in expected.items():
        a = by_item.get(key)
        if a is None:
            continue
        need_off = base.es[a.activity_id]
        delay = day_offset(project_start, exp) - need_off
        if delay <= 0:
            continue
        own = milestone_impacts(acts, base, milestones, {a.activity_id: delay})
        impact = max(own.values(), default=0)
        risks.append(ItemRisk(key, a.activity_id, to_date(project_start, need_off), exp[:10], delay,
                              base.tf[a.activity_id], base.tf[a.activity_id] <= 0, impact))
        delays[a.activity_id] = max(delays.get(a.activity_id, 0), delay)
    risks.sort(key=lambda r: (-r.impact_days, -r.delay_days, r.total_float, r.item_key))
    joint = milestone_impacts(acts, base, milestones, delays)
    return risks, joint, base


def expected_dates(pos: list[dict], updates: list[dict] | None = None) -> dict[str, tuple[str, str, str]]:
    """Expected delivery per item_key from PO lines, as {item_key: (date, po_number, line)}.

    A later `promised_date` update (from expediting_tracker results, applied in order) replaces the PO's date.
    When an item has several PO lines the latest date wins (the item is complete only when all lines arrive).
    """
    promised: dict[tuple[str, str], str] = {}
    keys: dict[tuple[str, str], str] = {}
    for po in pos:
        for ln in po.get("lines", []):
            k = (po["po_number"], str(ln["line"]))
            keys[k] = ln["item_key"]
            if ln.get("promised_date"):
                promised[k] = ln["promised_date"][:10]
    for res in updates or []:
        for u in res.get("updates", []):
            if u.get("field") == "promised_date" and u.get("new"):
                k = (u["po_number"], str(u["line"]))
                if k in keys:
                    promised[k] = u["new"][:10]
    out: dict[str, tuple[str, str, str]] = {}
    for k, date_ in promised.items():
        item = keys[k]
        if item not in out or date_ > out[item][0]:
            out[item] = (date_, k[0], k[1])
    return out
