"""Dev-case generator for #4 procurement_log_builder. Keys come from the date-math core and, where lead times are
not given, from the #5 range builder over the reference CSV. Run: `python -m kaya.specialists.procurement_log_builder.datagen`.
"""
from __future__ import annotations

import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from kaya.schemas import make_item_key
from kaya.specialists.lead_time_predictor import core as lt
from kaya.specialists.procurement_log_builder import core

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "evals" / "dev" / "procurement_log_builder"
FOOTER = "Synthetic test document, Kaya hackathon"
TODAY = "2026-12-05"


def _ref_rows() -> list:
    out = []
    with open(ROOT / "data" / "processed" / "lead_time_reference.csv", encoding="utf-8", newline="") as fh:
        for d in csv.DictReader(fh):
            f = lambda k: float(d[k]) if d[k] else None  # noqa: E731
            out.append(SimpleNamespace(category=d["category"], low_weeks=f("low_weeks"), mid_weeks=f("mid_weeks"),
                                       high_weeks=f("high_weeks"), as_of=d["as_of"], kind=d["kind"]))
    return out


def _write(case: dict) -> None:
    d = OUT / case["case_id"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "case.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")


def _case(cid: str, kind: str, inp: dict, key: dict, seed: int | None, notes: str) -> dict:
    return {"case_id": cid, "specialist": "procurement_log_builder", "split": "dev", "kind": kind, "trap": kind == "trap", "input": inp,
            "answer_key": key, "provenance": {"generator": "kaya.specialists.procurement_log_builder.datagen",
                                              "seed": seed, "sources": ["data/processed/lead_time_reference.csv"]},
            "notes": notes}


def given_lead_times(seed: int) -> dict:
    """Case with LeadTimeEstimate inputs for every item: pure date math."""
    rng = random.Random(seed)
    names = ["Main distribution board", "Rack power module", "Cooling plant starter", "Grounding bus", "Cable tray system"]
    items, lts, log = [], [], {}
    for i, n in enumerate(names):
        key = make_item_key(n, None, f"{n} {rng.random()}")
        weeks50 = [6, 14, 30, 52, 9][i] + rng.randint(0, 3)
        weeks90 = weeks50 + rng.randint(4, 20)
        off = [-30, 3, 150, 3, 200][i]  # days after the latest P50 order date: late, at risk, on track, ...
        need = (date.fromisoformat(TODAY) + timedelta(days=round(weeks50 * 7) + 28 + off)).isoformat()
        items.append({"item_key": key, "description": n, "need_on_site_date": need})
        lts.append({"item_key": key, "p10_weeks": max(1, weeks50 - 3), "p50_weeks": weeks50, "p90_weeks": weeks90,
                    "as_of": TODAY})
        e = core.build_entry(key, need, weeks50, weeks90, 14, 14, TODAY)
        log[key] = {k: e[k] for k in ("order_by_p50", "order_by_p90", "long_lead", "status")}
    inp = {"items": items, "schedule": None, "lead_times": lts, "submittal_review_days": 14, "shipping_days": 14,
           "today": TODAY}
    return _case("plb_dev_001", "synthetic", inp, {"expected_status": "ok", "log": log}, seed,
                 "Lead times supplied: pure order-by date math, statuses and long-lead flags.")


def reference_lead_times(seed: int) -> dict:
    """Case without lead times: ranges come from the reference table; one need date comes from a schedule CSV."""
    rng = random.Random(seed)
    d = OUT / "plb_dev_002"
    (d / "docs").mkdir(parents=True, exist_ok=True)
    rows = _ref_rows()
    specs = [("Metal-clad medium-voltage switchgear", "switchgear"), ("Substation power transformer", "transformer"),
             ("Standby diesel generator set", "generator")]
    items, log, sched = [], {}, []
    for i, (n, fam) in enumerate(specs):
        key = make_item_key(fam, None, f"{n} {rng.random()}")
        r = lt.build_range(lt.rows_in_family(rows, fam))
        off = [400, -20, 5][i]
        need = (date.fromisoformat(TODAY) + timedelta(days=core.weeks_to_days(r.p50) + 28 + off)).isoformat()
        it = {"item_key": key, "description": n}
        if i == 1:  # need date through a schedule activity
            it["activity_id"] = "A040"
            sched.append(("A040", need))
        else:
            it["need_on_site_date"] = need
        items.append(it)
        e = core.build_entry(key, need, r.p50, r.p90, 14, 14, TODAY)
        log[key] = {k: e[k] for k in ("order_by_p50", "order_by_p90", "long_lead", "status")}
    with open(d / "docs" / "schedule.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["activity_id", "name", "duration_days", "predecessors", "item_key", "start_date"])
        for aid, need in sched:
            w.writerow([aid, "Set equipment", 5, "", "", need])
    (d / "docs" / "README.txt").write_text(FOOTER + "\n", encoding="utf-8")
    inp = {"items": items, "schedule": {"path": "docs/schedule.csv"}, "lead_times": None,
           "submittal_review_days": 14, "shipping_days": 14, "today": TODAY}
    return _case("plb_dev_002", "real", inp, {"expected_status": "ok", "log": log}, seed,
                 "No lead times given: the category comes from the item, the range from the reference table.")


def trap(seed: int) -> dict:
    """Unknown item type and no lead time: must not invent one."""
    inp = {"items": [{"item_key": make_item_key("unknown", None, f"trap {seed}"),
                      "description": "Quantum busbar, superconducting", "need_on_site_date": "2027-11-01"}],
           "schedule": None, "lead_times": None, "submittal_review_days": 14, "shipping_days": 14, "today": TODAY}
    return _case("plb_dev_003", "trap", inp, {"expected_status": ["needs_review", "not_found"], "log": {}}, seed,
                 "Made-up item with no lead time and no reference rows: needs_review.")


def main() -> None:
    for c in (given_lead_times(11), reference_lead_times(22), trap(33)):
        _write(c)
        print(c["case_id"], len(c["answer_key"]["log"]), "log rows")


if __name__ == "__main__":
    main()
