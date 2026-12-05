"""Build the dev cases for item_record_linker (run from the repo root; idempotent).

    .venv/bin/python -m evals.dev.item_record_linker.build_cases

Synthetic records for fictional makers (dev name pool, seeds below 10000). Each item appears in 2 to 5 systems with
different wording per system; "twins" share the maker and category but differ in rating or model number, and the
twin pairs go into `near_miss_pairs`.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from kaya.datagen import names

HERE = Path(__file__).resolve().parent
SYSTEMS = ["spec", "bid", "po", "submittal", "delivery", "invoice"]

# category -> (wording variants, rating unit, ratings, extra unit spelling variants)
CATS = {
    "transformer": (["dry-type transformer", "transformer, dry type", "XFMR dry-type", "dry transformer"], "kVA",
                    [75, 150, 225, 300, 500, 750, 1000, 1500, 2000]),
    "pump": (["centrifugal pump", "pump, centrifugal", "end-suction pump", "ctrf. pump"], "hp",
             [5, 7.5, 10, 15, 20, 25, 30, 40, 50, 75, 100]),
    "drive": (["variable frequency drive", "VFD", "adjustable speed drive", "AC drive"], "hp",
              [10, 15, 25, 40, 60, 100, 150]),
    "genset": (["diesel generator set", "standby genset", "generator, diesel", "engine generator"], "kW",
               [100, 150, 200, 250, 500, 750, 1000, 1500, 2000]),
    "switchboard": (["distribution switchboard", "switchboard", "main switchboard, distribution",
                     "low-voltage switchboard"], "A", [800, 1200, 1600, 2000, 3000, 4000]),
    "ups": (["uninterruptible power supply", "UPS", "static UPS system", "UPS module"], "kVA",
            [20, 40, 60, 80, 100, 200, 300, 500]),
}


def rating_text(rng: random.Random, value: float, unit: str) -> tuple[str, float, str]:
    """A written form of a rating and the (value, unit) it parses to."""
    v = f"{value:g}"
    forms = [(f"{v} {unit}", value, unit), (f"{v}{unit.upper() if unit != 'A' else unit}", value, unit)]
    if unit == "kVA" and value >= 500 and value % 100 == 0:
        forms.append((f"{value / 1000:g} MVA", value / 1000, "MVA"))
    if unit == "kW":
        forms.append((f"{value:g} kilowatts", value, "kW"))
    if unit == "hp":
        forms.append((f"{v} HP", value, "hp"))
        forms.append((f"{value * 0.7457:.1f} kW", round(value * 0.7457, 1), "kW"))
    return rng.choice(forms)


def model_text(rng: random.Random, model: str) -> str:
    """The same model number written with other separators."""
    return rng.choice([model, model.replace("-", " "), model.replace("-", ""), model.lower()])


def make_model(rng: random.Random, used: set[str]) -> str:
    while True:
        m = f"{rng.choice('ABCDEFGHJKLMNPRSTUVWXYZ')}{rng.choice('ABCDEFGHJKLMNPRSTUVWXYZ')}-{rng.randint(100, 9999)}"
        if m not in used:
            used.add(m)
            return m


def record(rng, rid: str, system: str, item: dict, qty: int) -> dict:
    """One record of an item in a system, with varied wording and partly missing details."""
    cat = rng.choice(CATS[item["cat"]][0])
    rt, rv, ru = rating_text(rng, item["rating"], item["unit"])
    maker, model = item["maker"], item["model"]
    mt = model_text(rng, model)
    attrs = {"item_key": f"{item['cat']}-{system}", "description": cat}
    if system == "spec":
        text = rng.choice([f"Furnish {cat} rated {rt}, indoor, factory tested.",
                           f"{cat.capitalize()}, {rt}, three-phase, with accessories per drawings.",
                           f"Provide one {cat} with nominal rating {rt}."])
        attrs.update(rating_value=rv, rating_unit=ru)
    elif system == "bid":
        text = rng.choice([f"{maker} {mt} {cat} {rt}, qty {qty}, unit price as quoted",
                           f"Item: {cat} - {rt} - {maker}, model {mt}. Quantity {qty}"])
        attrs.update(manufacturer=maker, model=model, rating_value=rv, rating_unit=ru, qty=float(qty))
    elif system == "po":
        text = rng.choice([f"{cat}, {rt}, {maker}, cat no. {mt}", f"PO line: {maker} {cat} model {mt} rated {rt}"])
        attrs.update(manufacturer=maker, model=model, rating_value=rv, rating_unit=ru, qty=float(qty))
    elif system == "submittal":
        text = rng.choice([f"Submittal: {maker} {cat}. Model {mt}. Rated {rt}.",
                           f"Product data for {cat}, {maker}, {rt}, model {mt}"])
        attrs.update(manufacturer=maker, model=model, rating_value=rv, rating_unit=ru)
    elif system == "delivery":
        text = rng.choice([f"Delivered: {mt} {cat.split(',')[0]} x{qty}", f"{cat}, {maker}, model {mt}, {qty} ea received"])
        attrs.update(manufacturer=maker, model=model, qty=float(qty))
    else:
        text = rng.choice([f"Invoice line: {maker} {mt} {rt} x{qty}", f"{cat} {rt} ({maker}) model {mt} qty {qty}"])
        attrs.update(manufacturer=maker, model=model, rating_value=rv, rating_unit=ru, qty=float(qty))
    return {"system": system, "record_id": rid, "text": text, "attributes": attrs}


def build(case_id: str, seed: int, n_items: int, n_twins: int, systems: list[str], note: str, twin_kind: str = "rating",
          min_sys: int = 3) -> None:
    rng = random.Random(seed)
    makers = names.pick("dev", n_items, seed)
    used: set[str] = set()
    cats = list(CATS)
    items = []
    for i in range(n_items):
        cat = cats[i % len(cats)]
        ratings = CATS[cat][2]
        items.append({"cat": cat, "unit": CATS[cat][1], "rating": rng.choice(ratings), "maker": makers[i],
                      "model": make_model(rng, used)})
    twins = []
    for it in rng.sample(items, n_twins):
        t = dict(it)
        if twin_kind == "rating":
            t["rating"] = rng.choice([r for r in CATS[it["cat"]][2] if r != it["rating"]])
        t["model"] = make_model(rng, used)
        twins.append((it, t))
    records, clusters, near = [], [], []
    n = 0

    def emit(item, syss):
        nonlocal n
        ids = []
        for s in syss:
            n += 1
            rid = f"R{n:03d}"
            rec = record(rng, rid, s, item, rng.randint(1, 6))
            records.append(rec)
            ids.append((s, rid))
        return ids

    twin_of = {id(a): b for a, b in twins}
    for it in items:
        syss = rng.sample(systems, rng.randint(min(min_sys, len(systems)), len(systems)))
        syss = [s for s in systems if s in syss]
        if id(it) in twin_of and twin_kind == "model":  # a spec cannot tell two models of one rating apart
            syss = [s for s in syss if s != "spec"]
        ids = emit(it, syss)
        clusters.append([r for _, r in ids])
        if id(it) in twin_of:
            tsys = rng.sample(syss, min(2, len(syss)))
            tids = emit(twin_of[id(it)], [s for s in systems if s in tsys])
            clusters.append([r for _, r in tids])
            ia, ib = dict(ids), dict(tids)
            near += [[ia[s], ib[s]] for s in ia if s in ib]
    rng.shuffle(records)
    d = HERE / case_id
    d.mkdir(exist_ok=True)
    case = {"case_id": case_id, "specialist": "item_record_linker", "split": "dev", "kind": "synthetic", "trap": False,
            "input": {"records": records},
            "answer_key": {"expected_status": "ok", "clusters": clusters, "near_miss_pairs": near},
            "provenance": {"generator": "evals.dev.item_record_linker.build_cases", "seed": seed, "sources": []},
            "notes": note}
    (d / "case.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def build_trap(case_id: str, seed: int) -> None:
    """Records with no identifying detail: two generic motors and two generic pumps, nothing to tell them apart."""
    rng = random.Random(seed)
    maker = names.pick("dev", 1, seed)[0]
    recs = [
        {"system": "spec", "record_id": "T1", "text": "Furnish motor, as required.", "attributes": {
            "item_key": "motor-a", "description": "motor"}},
        {"system": "po", "record_id": "T2", "text": "Motor", "attributes": {"item_key": "motor-b",
                                                                              "description": "motor"}},
        {"system": "bid", "record_id": "T3", "text": f"{maker} motor, price on request", "attributes": {
            "item_key": "motor-c", "description": "motor", "manufacturer": maker}},
        {"system": "delivery", "record_id": "T4", "text": "Pump delivered", "attributes": {
            "item_key": "pump-a", "description": "pump"}},
    ]
    rng.shuffle(recs)
    d = HERE / case_id
    d.mkdir(exist_ok=True)
    case = {"case_id": case_id, "specialist": "item_record_linker", "split": "dev", "kind": "trap", "trap": True,
            "input": {"records": recs},
            "answer_key": {"expected_status": ["needs_review", "not_found"], "clusters": [[r["record_id"]] for r in recs],
                           "near_miss_pairs": [["T1", "T2"], ["T1", "T3"], ["T2", "T3"]]},
            "provenance": {"generator": "evals.dev.item_record_linker.build_cases", "seed": seed, "sources": []},
            "notes": "Trap: generic records with no model, rating or tag cannot be linked; merging any is a guess."}
    (d / "case.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    build("ril_dev_001", 2601, 4, 2, ["spec", "bid", "po", "submittal"], "4 systems, 4 items, 2 rating near-misses.")
    build("ril_dev_002", 2602, 6, 3, SYSTEMS, "6 systems, 6 items, 3 near-miss twins (same maker, other rating).")
    build("ril_dev_003", 2603, 5, 2, ["spec", "bid", "po", "delivery", "invoice"],
          "5 systems; twins differ only by model number (same rating and maker).", twin_kind="model")
    build("ril_dev_004", 2604, 8, 4, SYSTEMS, "Larger set: 8 items, 4 near-miss twins, unit variants (MVA, kW for hp).",
          min_sys=2)
    build_trap("ril_dev_005", 2605)


if __name__ == "__main__":
    main()
