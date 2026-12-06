"""Builder for lead_time_predictor held-out cases (seeds 10050+). Leave-one-source-out against inputs/lead_time_reference.csv."""
import sys, csv, json
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from lib import *
SPEC = "lead_time_predictor"
ROWS = list(csv.DictReader(open(INPUTS / "lead_time_reference.csv")))
U = {"woodmac_summary": "https://www.powermag.com/wp-content/uploads/2026/01/making-the-connection-executive-summary-september-2025.pdf",
     "powermag_article": "https://powermag.com/transformers-in-2026-shortage-scramble-or-self-inflicted-crisis/",
     "woodmac_2024": "https://www.woodmac.com/link/0b3844ecff9f4be986bafa4a487c060a.aspx",
     "niac": next(r["source_url"] for r in ROWS if "cisa.gov" in r["source_url"]),
     "dcf": "https://www.datacenterfrontier.com/energy/article/55281190/generac-sharpens-focus-on-data-center-power-with-scalable-diesel-and-natural-gas-generators",
     "capacity": "https://capacityglobal.com/news/two-year-generator-waits-push-data-centre-builders-tp-procure/"}
for v in U.values(): assert any(r["source_url"] == v for r in ROWS), v
def rows_of(url, cats): return [r for r in ROWS if r["source_url"] == url and r["category"] in cats]
def val(rs):
    r0 = rs[0]
    lo, mid, hi = (float(r0[k]) if r0[k] else None for k in ("low_weeks", "mid_weeks", "high_weeks"))
    return (mid if mid is not None else (lo + hi) / 2), (lo, hi)
# relevant-row families (my reading of the table, used only to state the expected status)
FAM = {"switchgear": {"switchgear", "power_systems_and_switchgear_industry_norm"},
       "gsu_transformer": {"gsu_transformer", "large_power_or_gsu_transformer"},
       "power_transformer": {"power_transformer", "large_power_or_gsu_transformer", "transformer_average_2024", "gsu_transformer"},
       "hv_transformer": {"hv_transformer", "large_power_or_gsu_transformer", "power_transformer"},
       "generator": {"generator", "generator_diesel_datacenter_one_maker", "power_systems_and_switchgear_industry_norm"},
       "transformer": {"power_transformer", "gsu_transformer", "large_power_or_gsu_transformer", "transformer_average_2024"}}
EXACT = {"switchgear": {"switchgear"}, "gsu_transformer": {"gsu_transformer"}, "power_transformer": {"power_transformer"}, "hv_transformer": {"hv_transformer"}, "generator": {"generator", "generator_diesel_datacenter_one_maker"}, "transformer": {"power_transformer", "transformer_average_2024", "transformer_average_2021"}}

def build(n, seed, item, cat_expected, cat_input, url_key, target_cats, order_date, region="US", trap=None, status=None, notes=""):
    r = rng(seed); d = case_dir(SPEC, n)
    inp = {"item": item, "category": cat_input, "region": region, "order_date": order_date}
    key = {}
    env = None
    if trap in ("unknown",):
        key = {"category": None, "published_value_weeks": None, "excluded_source_url": None, "trap_reason": notes}
    else:
        url = U[url_key]; env = {"KAYA_LEADTIME_EXCLUDE_URLS": url}
        tr = rows_of(url, target_cats); assert tr, (n, url_key)
        pv, (lo, hi) = val(tr)
        rem = [x for x in ROWS if x["source_url"] != url]
        fam_rem = [x for x in rem if x["category"] in FAM[cat_expected]]; ex_rem = [x for x in rem if x["category"] in EXACT[cat_expected]]
        key = {"category": cat_expected, "published_value_weeks": float(pv), "excluded_source_url": url, "published_range_weeks": [lo, hi],
               "published_row_categories": [x["category"] for x in tr], "reference_rows_remaining_family": len(fam_rem), "reference_rows_remaining_exact_category": len(ex_rem),
               "coverage_rule": "published_value_weeks must lie inside [p10_weeks, p90_weeks] of the specialist output; P50 error is reported as |p50 - published|"}
        if len(ex_rem) >= 2: pass
        elif len(fam_rem) >= 2 and status is None: key["expected_status"] = ["ok", "needs_review"]
        elif len(fam_rem) < 2 and status is None: key["expected_status"] = ["needs_review"]
    if status: key["expected_status"] = status
    kind = "trap" if (trap or key.get("expected_status") == ["needs_review"]) else "real"
    write_case(SPEC, n, d, kind, inp, key, {"generator": "evals/heldout/_build/b5.py", "seed": seed, "sources": ["data/processed/lead_time_reference.csv (main 879f551)"], "names": "n/a (no fictional names)"},
               notes or "Leave one source out.", trap=(kind == "trap"), eval_env=env)
    if kind == "trap" and "expected_status" not in key:
        pass

def it(desc, rating=None, unit=None, mfr=None, key_="x"):
    return {"item_key": key_, "description": desc, "manufacturer": mfr, "model": None, "rating_value": rating, "rating_unit": unit, "qty": 1.0, "tag": None}

CFG = lambda: [
 (1, 10051, it("15 kV metal-clad switchgear lineup, 3000 A main, 8 cubicles", 3000, "A", key_="mc-swgr-15kv-3000a-91ae"), "switchgear", "switchgear", "woodmac_summary", {"switchgear"}, "2026-12-15"),
 (2, 10052, it("480 V low-voltage switchgear, two main-tie-main lineups", 4000, "A", key_="lv-swgr-4000a-27bc"), "switchgear", None, "powermag_article", {"switchgear"}, "2027-01-20", "US"),
 (3, 10053, it("Generator step-up transformer, 120 MVA, 138/13.8 kV", 120, "MVA", key_="gsu-xfmr-120mva-4d10"), "gsu_transformer", "gsu_transformer", "woodmac_summary", {"gsu_transformer"}, "2026-12-30"),
 (4, 10054, it("Large power transformer, 75 MVA, 230/34.5 kV substation", 75, "MVA", key_="lpt-75mva-b3f8"), "power_transformer", None, "woodmac_summary", {"power_transformer"}, "2027-02-01"),
 (5, 10055, it("High-voltage transformer for 138 kV interconnection", 100, "MVA", key_="hv-xfmr-138kv-6c2e"), "hv_transformer", None, "capacity", {"hv_transformer"}, "2027-03-01"),
 (6, 10056, it("Diesel generator set, 2000 kW standby, data center", 2000, "kW", key_="dgs-2000kw-f1a7"), "generator", "generator", "capacity", {"generator"}, "2026-12-20"),
 (7, 10057, it("Diesel generator set 2.5 MW, factory-direct order", 2500, "kW", key_="dgs-2500kw-0be5"), "generator", None, "dcf", {"generator_diesel_datacenter_one_maker"}, "2027-01-08"),
 (8, 10058, it("Transformer, 2500 kVA liquid-filled padmount", 2500, "kVA", key_="pad-xfmr-2500kva-d7a1"), "transformer", None, "woodmac_2024", {"transformer_average_2024"}, "2026-12-18"),
]
if __name__ == "__main__":
    for c in CFG():
        n, seed, item, ce, ci, uk, tc, od = c[:8]
        extra = {}
        if n == 7: extra = {"status": ["needs_review"], "notes": "Only one generator row remains once the vendor-claim source is excluded (fewer than 2 rows): correct output is needs_review."}
        if n in (5,): extra = {"notes": "Leave-one-source-out: the anecdote source is excluded; no hv_transformer row remains, only related transformer rows."}
        build(n, seed, item, ce, ci, uk, tc, od, **extra)
    build(9, 10059, it("Quantum busbar, superconducting 6 kA feeder section", 6, "kA", key_="quantum-busbar-6ka-aa00"), None, None, None, None, "2027-02-10", trap="unknown", notes="Trap: a made-up product ('quantum busbar') with no reference rows; correct output is needs_review or not_found.")
    build(10, 10060, it("Centrifugal water chiller, 1000 ton, data center cooling plant", 1000, "ton", key_="chiller-1000ton-53d2"), None, None, None, None, "2027-01-25", trap="unknown", notes="Trap: category not in the lead-time reference table (no chiller rows); correct output is needs_review or not_found, not an invented range.")
    print("ok")
