"""Dev-case generator for #24 schedule_delivery_risk: synthetic data-center electrical fit-out schedules with seeded
late POs. The answer key is computed here with an independent memoised longest-path pass (not `core.py`).

Run from the repo root: `python -m kaya.specialists.schedule_delivery_risk.datagen`. Dev seeds only (< 10000).
"""
from __future__ import annotations

import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

from kaya.schemas import make_item_key

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "evals" / "dev" / "schedule_delivery_risk"
FOOTER = "Synthetic test document, Kaya hackathon"
NAMES = ROOT / "data" / "processed" / "fictional_names_dev.txt"


def pick(n: int, seed: int) -> list[str]:
    """n distinct fictional dev-pool company names, deterministic in the seed."""
    pool = [ln.strip() for ln in NAMES.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    return random.Random(seed).sample(pool, n)


EQUIPMENT = ["medium-voltage switchgear", "power transformer", "standby generator", "UPS system", "power distribution unit",
             "automatic transfer switch", "busway", "paralleling switchgear", "static transfer switch", "battery cabinet"]


def build_schedule(rng: random.Random, n_trains: int, n_fill: int) -> tuple[list[dict], list[str]]:
    """Return schedule rows (dicts of the CSV columns) and milestone ids."""
    rows: list[dict] = []

    def add(name: str, dur: int, preds: list[str], item: str | None = None) -> str:
        aid = f"A{len(rows) + 1:03d}"
        rows.append({"activity_id": aid, "name": name, "duration_days": dur, "predecessors": ";".join(preds),
                     "item_key": item or ""})
        return aid

    ntp = add("Notice to proceed", 1, [])
    civil = [ntp]
    for i in range(1, 7):
        civil.append(add(f"Site and duct bank package {i}", rng.randint(8, 25), [civil[-1]]))
    tests = []
    for t in range(n_trains):
        eq = EQUIPMENT[t % len(EQUIPMENT)]
        cat = eq
        item = make_item_key(cat, None, f"{eq} train {t} {rng.random()}")
        sub0 = add(f"Prepare {eq} submittal {t + 1}", rng.randint(5, 15), [ntp])
        sub1 = add(f"Review and approve {eq} submittal {t + 1}", rng.randint(10, 20), [sub0])
        pad = add(f"Equipment pad for {eq} {t + 1}", rng.randint(6, 18), [civil[rng.randint(1, 6)]])
        setp = add(f"Set {eq} {t + 1}", rng.randint(3, 8), [pad, sub1], item)
        last = setp
        for k in range(n_fill // n_trains):
            last = add(f"{eq.capitalize()} {t + 1} work step {k + 1}", rng.randint(3, 14), [last])
        tests.append(add(f"Test {eq} {t + 1}", rng.randint(3, 9), [last]))
    half = max(2, len(tests) // 2)
    m1 = add("Power energized", 1, tests[:half])
    com = [m1]
    for i in range(3):
        com.append(add(f"Integrated commissioning step {i + 1}", rng.randint(5, 12), [com[-1]] + (tests[half:] if i == 0 else [])))
    m2 = add("Substantial completion", 1, [com[-1]])
    return rows, [m1, m2]


def longest(rows: list[dict], constraints: dict[str, int]) -> tuple[dict[str, int], dict[str, int]]:
    """Independent early start/finish by memoised recursion with start-no-earlier-than constraints."""
    by = {r["activity_id"]: r for r in rows}
    ef: dict[str, int] = {}
    es: dict[str, int] = {}

    def fin(a: str) -> int:
        if a in ef:
            return ef[a]
        preds = [p for p in by[a]["predecessors"].split(";") if p]
        s = max([fin(p) for p in preds] + [constraints.get(a, 0)])
        es[a] = s
        ef[a] = s + int(by[a]["duration_days"])
        return ef[a]

    for a in by:
        fin(a)
    return es, ef


def total_floats(rows: list[dict], milestones: list[str]) -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
    """Total float against milestone anchors (independent of core.py); returns es, ef, tf."""
    es, ef = longest(rows, {})
    finish = max(ef.values())
    succ: dict[str, list[str]] = {r["activity_id"]: [] for r in rows}
    for r in rows:
        for p in [p for p in r["predecessors"].split(";") if p]:
            succ[p].append(r["activity_id"])
    lf: dict[str, int] = {}

    def late_finish(a: str) -> int:
        if a in lf:
            return lf[a]
        d = [late_finish(s) - int(next(r for r in rows if r["activity_id"] == s)["duration_days"]) for s in succ[a]]
        b = min(d) if d else finish
        if a in milestones:
            b = min(b, ef[a])
        lf[a] = b
        return b

    tf = {a: late_finish(a) - ef[a] for a in es}
    return es, ef, tf


def make_case(idx: int, seed: int, n_trains: int, n_fill: int, n_crit: int, trap: bool = False,
              use_updates: bool = False) -> dict:
    """Write one case directory and return its case dict."""
    rng = random.Random(seed)
    rows, miles = build_schedule(rng, n_trains, n_fill)
    start = date(2027, 1, 4) + timedelta(days=rng.randint(0, 60))
    cid = f"sd_dev_{idx:03d}"
    d = OUT / cid
    (d / "docs").mkdir(parents=True, exist_ok=True)
    if trap:  # seed a dependency cycle: the first civil package waits for the last commissioning step
        rows[1]["predecessors"] = rows[-2]["activity_id"]
    with open(d / "docs" / "schedule.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["activity_id", "name", "duration_days", "predecessors", "item_key"])
        w.writeheader()
        w.writerows(rows)
    (d / "docs" / "README.txt").write_text(FOOTER + "\n", encoding="utf-8")
    vendors = pick(n_trains, seed)
    item_rows = [r for r in rows if r["item_key"]]
    key: dict = {"expected_status": ["needs_review", "not_found"] if trap else "ok"}
    pos: list[dict] = []
    updates: list[dict] = []
    if not trap:
        es, ef, tf = total_floats(rows, miles)
        order = sorted(item_rows, key=lambda r: tf[r["activity_id"]])
        crit = order[:n_crit]
        slack = [r for r in order if tf[r["activity_id"]] >= 12][-2:]
        delays: dict[str, int] = {}
        for r in crit:
            delays[r["item_key"]] = tf[r["activity_id"]] + rng.randint(3, 20)
        for r in slack:
            delays[r["item_key"]] = rng.randint(max(1, tf[r["activity_id"]] // 2), tf[r["activity_id"]])
        cons = {r["activity_id"]: es[r["activity_id"]] + delays[r["item_key"]] for r in item_rows if r["item_key"] in delays}
        _, ef2 = longest(rows, cons)
        key["milestone_impacts"] = {m: ef2[m] - ef[m] for m in miles}
        crit_keys = []
        for r in item_rows:  # seeded critical = standalone impact > 0
            if r["item_key"] in delays:
                _, e1 = longest(rows, {r["activity_id"]: cons[r["activity_id"]]})
                if max(e1[m] - ef[m] for m in miles) > 0:
                    crit_keys.append(r["item_key"])
        key["critical_items"] = crit_keys
        for i, r in enumerate(item_rows):
            need = start + timedelta(days=es[r["activity_id"]])
            dl = delays.get(r["item_key"], -rng.randint(0, 25))
            promised = need + timedelta(days=dl)
            note = "" if dl <= 0 else " Supplier note: shipment held at factory."
            hidden = use_updates and r["item_key"] in delays and i % 2 == 0
            po = f"PO-{7000 + idx * 100 + i}"
            line_promised = need - timedelta(days=rng.randint(0, 10)) if hidden else promised
            pos.append({"po_number": po, "vendor": {"name": vendors[i % len(vendors)], "country": "US"},
                        "lines": [{"line": "1", "item_key": r["item_key"], "description": r["name"] + "." + note,
                                   "qty": 1, "unit_price": float(rng.randint(40, 900) * 1000),
                                   "promised_date": line_promised.isoformat(), "need_date": need.isoformat()}]})
            if hidden:
                updates.append({"updates": [{"po_number": po, "line": "1", "field": "promised_date",
                                             "old": line_promised.isoformat(), "new": promised.isoformat(),
                                             "message_id": f"m{i}"}], "slips": [], "chase_emails": [], "state_version": 1})
    case = {
        "case_id": cid, "specialist": "schedule_delivery_risk", "split": "dev", "kind": "trap" if trap else "synthetic", "trap": trap,
        "input": {"schedule": {"path": "docs/schedule.csv"}, "project_start": start.isoformat(), "milestones": miles,
                  "pos": pos, "updates": updates or None, "lead_times": None},
        "answer_key": key,
        "provenance": {"generator": "kaya.specialists.schedule_delivery_risk.datagen", "seed": seed, "sources": []},
        "notes": ("Dependency cycle in the schedule: must not rank." if trap else
                  f"{len(rows)} activities, {n_crit} seeded critical late POs, 2 late POs with float, others on time"
                  + ("; some slips only appear in the expediting updates" if updates else "")),
    }
    (d / "case.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
    return case


def main() -> None:
    specs = [(1, 101, 6, 42, 3, False, False), (2, 202, 8, 48, 4, False, False), (3, 303, 8, 56, 5, False, True),
             (4, 404, 10, 70, 3, False, True), (5, 505, 6, 42, 3, True, False)]
    for s in specs:
        c = make_case(*s)
        n = sum(1 for _ in open(OUT / c["case_id"] / "docs" / "schedule.csv")) - 1
        print(c["case_id"], n, "activities", c["answer_key"].get("critical_items"), c["answer_key"].get("milestone_impacts"))


if __name__ == "__main__":
    main()
