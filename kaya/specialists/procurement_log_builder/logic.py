"""Glue between the engine hooks and the date-math core for #4: need dates, lead times, log rows, evidence specs."""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from typing import Any, Sequence

from kaya.specialists.lead_time_predictor import core as lt
from kaya.specialists.lead_time_predictor.logic import pick_family
from kaya.specialists.procurement_log_builder import core

DATE_COLUMNS = ("start_date", "need_date", "early_start")


@dataclass
class EvSpec:
    """A quote to cite: kind 'schedule' (row of the schedule CSV) or 'reference' (row of the lead-time table)."""

    kind: str
    row: int
    quote: str
    url: str | None = None


@dataclass
class Outcome:
    """Status, result dict, evidence specs, findings (evidence by index), unresolved items and warnings."""

    status: str
    result: dict
    evidence: list[EvSpec] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)
    question: str | None = None
    warnings: list[str] = field(default_factory=list)


def schedule_dates(text: str) -> dict[str, tuple[str, int, str]]:
    """activity_id -> (ISO date, 1-based data row, activity name) from a schedule CSV with a date column."""
    out: dict[str, tuple[str, int, str]] = {}
    for i, raw in enumerate(csv.DictReader(io.StringIO(text)), start=1):
        d = {(k or "").strip(): (v or "").strip() for k, v in raw.items()}
        col = next((c for c in DATE_COLUMNS if d.get(c)), None)
        if d.get("activity_id") and col:
            out[d["activity_id"]] = (d[col][:10], i, d.get("name", ""))
    return out


def compute(inp: dict, rows: Sequence[Any], schedule_text: str | None, today: str,
            llm_categories: dict[str, str] | None = None) -> Outcome:
    """Build the log. Items without a need date or a lead time are listed in `warnings` and make the status
    needs_review (the resolvable rows are still returned)."""
    given = {e["item_key"]: e for e in (inp.get("lead_times") or [])}
    sdates = schedule_dates(schedule_text) if schedule_text else {}
    avail = lt.families_in(rows)
    review, ship = int(inp.get("submittal_review_days", 14)), int(inp.get("shipping_days", 14))
    log: list[dict] = []
    ev: list[EvSpec] = []
    findings: list[dict] = []
    problems: list[str] = []
    for it in inp["items"]:
        key = it["item_key"]
        need, need_ev = it.get("need_on_site_date"), None
        if not need and it.get("activity_id") in sdates:
            need, row, name = sdates[it["activity_id"]]
            need_ev = EvSpec("schedule", row, name)
        if not need:
            problems.append(f"{key}: no need-on-site date (give need_on_site_date, or a schedule with a date column)")
            continue
        item_ev: list[EvSpec] = [need_ev] if need_ev else []
        if key in given:
            p50, p90, basis = float(given[key]["p50_weeks"]), float(given[key]["p90_weeks"]), "supplied lead time"
        else:
            fam = pick_family(None, (llm_categories or {}).get(key), it.get("description", ""), avail)
            rng = lt.build_range(lt.rows_in_family(rows, fam)) if fam else None
            if rng is None:
                problems.append(f"{key}: no lead time supplied and fewer than {lt.MIN_ROWS} reference rows for its category")
                continue
            p50, p90, basis = rng.p50, rng.p90, f"reference table ({fam})"
            item_ev += [EvSpec("reference", r.row, r.quote, r.source_url) for r in rng.rows[:4]]
        e = core.build_entry(key, need, p50, p90, review, ship, today)
        log.append(e)
        ev.extend(item_ev)
        findings.append({"claim": (f"{key}: order by {e['order_by_p50']} (P50) or {e['order_by_p90']} (P90) to be on site "
                                   f"{need}; {e['days_of_float_today']} days of float today; status {e['status']} "
                                   f"({basis}: P50 {p50} weeks, P90 {p90} weeks, review {review} d, shipping {ship} d)."),
                         "label": e["status"], "confidence": 0.9 if basis == "supplied lead time" else 0.78,
                         "evidence": list(range(len(ev) - len(item_ev), len(ev)))})
    q = None
    status = "ok"
    if problems:
        status, q = "needs_review", "Cannot build every row: " + "; ".join(problems)
    if not log and not problems:
        status = "not_found"
    return Outcome(status, {"log": log}, ev, findings, q, problems)
