"""Builders for #4 procurement_log_builder."""
import json
import random
import sys
from datetime import date, timedelta

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import *

TODAY = date(2027, 1, 11)


def log_row(need: date, p50: int, p90: int, review: int, ship: int, today: date) -> dict:
    ob50 = need - timedelta(days=p50 * 7 + review + ship)
    ob90 = need - timedelta(days=p90 * 7 + review + ship)
    status = "late" if today > ob50 else ("at_risk" if today > ob90 else "on_track")
    return {"need_by": iso(need), "order_by_p50": iso(ob50), "order_by_p90": iso(ob90),
            "days_of_float_today": (ob50 - today).days, "long_lead": p50 >= 26, "status": status}


def need_for(target: str, p50: int, p90: int, review: int, ship: int, today: date, rng: random.Random) -> date:
    """Pick a need date whose status is `target` with at least 12 days of margin to each boundary."""
    base = today + timedelta(days=p50 * 7 + review + ship)  # need date where order_by_p50 == today
    gap = (p90 - p50) * 7
    if target == "late":
        off = -rng.randint(15, 90)
    elif target == "risk":
        off = rng.randint(12, max(13, gap - 12))
    else:
        off = gap + rng.randint(12, 120)
    return base + timedelta(days=off)


def plb_case(n, seed, items, review=14, ship=14, schedule_for=None, today=TODAY, notes=""):
    """items: (category, description, rating_value, rating_unit, qty, tag, target, p10, p50, p90, activity)."""
    spec = "procurement_log_builder"
    rng = random.Random(seed)
    inp_items, lts, key, needs = [], [], {}, []
    for (cat, desc, rv, ru, qty, tag, target, p10, p50, p90, act) in items:
        need = need_for(target, p50, p90, review, ship, today, rng)
        needs.append(need)
        k = make_item_key(cat, f"{rv}{ru}" if rv else None, desc)
        it = {"item_key": k, "description": desc, "rating_value": rv, "rating_unit": ru, "qty": qty}
        if tag:
            it["tag"] = tag
        if schedule_for is None:
            it["need_on_site_date"] = iso(need)
        if act:
            it["activity_id"] = act
        inp_items.append(it)
        lts.append({"item_key": k, "p10_weeks": p10, "p50_weeks": p50, "p90_weeks": p90, "as_of": iso(today)})
        row = log_row(need, p50, p90, review, ship, today)
        assert row["status"] == {"late": "late", "risk": "at_risk", "ok": "on_track"}[target]
        key[k] = row
    inp = {"items": inp_items, "lead_times": lts, "submittal_review_days": review, "shipping_days": ship, "today": iso(today)}
    files, facts = {}, []
    if schedule_for is not None:
        rows = [["Activity ID", "Activity name", "Start", "Finish", "Material needed on site by"]]
        for it, nd, src in zip(inp_items, needs, items):
            rows.append([src[10], schedule_for[src[10]], iso(nd), iso(nd + timedelta(days=21)), iso(nd)])
            facts.append({"doc": "docs/schedule.xlsx", "text": iso(nd)})
        files["docs/schedule.xlsx"] = xlsx_bytes({"Schedule": rows}, widths={"Schedule": [12, 36, 12, 12, 26]})
        inp["schedule"] = {"path": "docs/schedule.xlsx", "title": "Project schedule"}
    return write_case(spec, n, "synthetic", inp,
                      {"expected_status": "ok", "log": key,
                       "rules": "order_by = need_by - (weeks*7 + review_days + shipping_days); long_lead if p50 >= 26 weeks; "
                                "late if today > order_by_p50; at_risk if order_by_p90 < today <= order_by_p50; else on_track"},
                      {"generator": "evals/heldout/_build_ho2/b_time_vendor.py", "seed": seed, "sources": [], "seeded_facts": facts},
                      notes, files=files)


def build_plb():
    c1 = [("switchgear", "Low-voltage switchgear lineup, 4000 A", 4000, "A", 1, "SWG-1", "ok", 36, 44, 56, None),
          ("generator", "Standby diesel generator set, 2000 kW", 2000, "kW", 2, "GEN-1", "ok", 44, 52, 60, None),
          ("transformer", "Dry-type transformer, 1000 kVA", 1000, "kVA", 2, "TX-2", "risk", 20, 26, 34, None),
          ("panelboard", "Distribution panelboard, 400 A", 400, "A", 8, None, "late", 8, 12, 16, None),
          ("busway", "Feeder busway, 1600 A", 1600, "A", 1, None, "risk", 12, 16, 22, None),
          ("ups", "UPS module, 500 kVA", 500, "kVA", 2, "UPS-A", "ok", 24, 30, 38, None)]
    plb_case(1, 30041, c1, notes="6 items with given lead times and need dates; default 14-day review and shipping.")
    c2 = [("ats", "Automatic transfer switch, 1200 A", 1200, "A", 2, "ATS-1", "risk", 14, 18, 24, None),
          ("pdu", "Power distribution unit, 150 kVA", 150, "kVA", 6, None, "ok", 10, 14, 20, None),
          ("switchboard", "Main switchboard, 3000 A", 3000, "A", 1, "MSB", "ok", 34, 42, 52, None),
          ("cable", "Medium-voltage cable, 15 kV, 500 kcmil", 500, "kcmil", 3200, None, "late", 8, 10, 14, None),
          ("transformer", "Pad-mounted transformer, 2500 kVA", 2500, "kVA", 2, "TX-1", "risk", 70, 96, 128, None),
          ("lighting", "LED high-bay luminaires", None, None, 240, None, "late", 4, 6, 10, None),
          ("breaker", "Molded-case breakers, 250 A frame", 250, "A", 30, None, "ok", 6, 9, 12, None)]
    plb_case(2, 30042, c2, review=21, ship=35, notes="7 items, 21-day review and 35-day shipping overrides; mix of statuses.")
    c3 = [("switchboard", "Main switchboard, 2500 A", 2500, "A", 1, "MSB-1", "ok", 30, 38, 48, "A1010"),
          ("generator", "Standby diesel generator set, 1500 kW", 1500, "kW", 1, "G-1", "risk", 40, 50, 62, "A1020"),
          ("cable tray", "Aluminum cable tray, 24 in. wide", 24, "in", 900, None, "ok", 4, 6, 9, "A1030"),
          ("lighting control", "Lighting control panel", None, None, 4, "LCP", "late", 6, 8, 12, "A1040"),
          ("ats", "Automatic transfer switch, 800 A", 800, "A", 2, "ATS-2", "risk", 16, 20, 26, "A1050")]
    names_ = {"A1010": "Set main switchboard", "A1020": "Set standby generator", "A1030": "Install feeder cable tray",
              "A1040": "Install lighting control panels", "A1050": "Install automatic transfer switch"}
    plb_case(3, 30043, c3, schedule_for=names_,
             notes="Need dates are given only in the schedule workbook (column 'Material needed on site by'), keyed by activity id.")
    c4 = [("transformer", "Power transformer, 40 MVA", 40, "MVA", 1, "XFMR-1", "risk", 80, 100, 128, None),
          ("switchgear", "Medium-voltage switchgear, 15 kV", 15, "kV", 1, "MVS-1", "late", 36, 44, 56, None),
          ("generator", "Standby generator set, 3000 kW", 3000, "kW", 3, "GEN-A", "late", 50, 60, 72, None),
          ("bus duct", "Isolated phase bus duct", None, None, 1, None, "risk", 16, 20, 26, None),
          ("relay panel", "Protection relay panels", None, None, 6, None, "ok", 12, 16, 22, None)]
    plb_case(4, 30044, c4, review=28, ship=21, today=date(2027, 2, 1),
             notes="Long-lead package, review 28 days, shipping 21 days, different 'today'; mix of late, at risk and on track.")
    spec = "procurement_log_builder"
    k1 = make_item_key("switchgear", "2000A", "Switchgear lineup, 2000 A")
    k2 = make_item_key("generator", "1000kW", "Generator set, 1000 kW")
    k3 = make_item_key("controls", None, "Special controls cabinet")
    items = [{"item_key": k1, "description": "Switchgear lineup, 2000 A", "rating_value": 2000, "rating_unit": "A", "qty": 1,
              "need_on_site_date": "2027-10-01"},
             {"item_key": k2, "description": "Generator set, 1000 kW", "rating_value": 1000, "rating_unit": "kW", "qty": 1,
              "need_on_site_date": "2027-09-15"},
             {"item_key": k3, "description": "Special controls cabinet", "qty": 1}]
    lts = [{"item_key": k1, "p10_weeks": 36, "p50_weeks": 44, "p90_weeks": 56, "as_of": "2027-01-11"},
           {"item_key": k2, "p10_weeks": 44, "p50_weeks": 52, "p90_weeks": 60, "as_of": "2027-01-11"}]
    rows = {k1: log_row(date(2027, 10, 1), 44, 56, 14, 14, TODAY), k2: log_row(date(2027, 9, 15), 52, 60, 14, 14, TODAY)}
    write_case(spec, 5, "trap",
               {"items": items, "lead_times": lts, "submittal_review_days": 14, "shipping_days": 14, "today": "2027-01-11"},
               {"expected_status": trap_status("needs_review"), "log": rows, "unresolvable_items": [k3]},
               {"generator": "evals/heldout/_build_ho2/b_time_vendor.py", "seed": 30045, "sources": [], "seeded_facts": []},
               "Trap: the third item has neither a need date, an activity id, a schedule nor a lead time, so no order-by date can be computed; "
               "the right answer flags it for a person. The other two rows are still computable.")


if __name__ == "__main__":
    build_plb()
    print("plb done")
