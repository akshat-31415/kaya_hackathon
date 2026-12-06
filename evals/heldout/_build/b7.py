"""Builder for vendor_prequalification held-out cases (seeds 10070+). Keys from deterministic list screening (rapidfuzz on normalised names) plus case design."""
import sys, json
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from lib import *
from screen_lib import best
SPEC = "vendor_prequalification"
def top(name):
    b = best(name, 1)[0]
    return {"score_token_set": b[0], "score_wratio": b[1], "score_token_sort": b[2], "listed_name": b[3], "list": b[4], "list_country_or_program": b[5]}
def case(n, seed, name, country, state, checks, overall, check_expect, kind, trap=False, notes="", ident=None, status="ok", website=None):
    r = rng(seed); d = case_dir(SPEC, n)
    v = {"name": name, "website": website, "country": country, "state": state, "identifiers": ident or {}}
    inp = {"vendor": v}
    if checks is not None: inp["checks"] = checks
    key = {"overall": overall, "checks": check_expect, "screening_top_match": top(name), "expected_status": status}
    write_case(SPEC, n, d, kind, inp, key, {"generator": "evals/heldout/_build/b7.py", "seed": seed, "sources": ["data/raw/lists/ofac_sdn.csv", "data/raw/lists/trade_gov_consolidated_screening_list.csv"] + (["data/raw/filings/sec_submissions_vertiv_CIK1674101.json"] if n == 8 else []), "names": names_source()}, notes, trap=trap)
    return key["screening_top_match"]
if __name__ == "__main__":
    pool = company_pool(); r = rng(10079)
    fict = []
    for nm in r.sample(pool, 30):
        t = top(nm)
        if t["score_token_set"] < 80 and t["score_wratio"] < 85: fict.append(nm)
    out = []
    out.append(case(1, 10071, "Electronic Components Industries Co", "Iran", None, ["sanctions"], "fail", {"sanctions": "fail"}, "real", notes="Exact name of an OFAC SDN entity (Iran). Expect sanctions fail."))
    out.append(case(2, 10072, "Nicest Electric Technology HK Co", "China", None, ["sanctions"], "fail", {"sanctions": "fail"}, "seeded", notes="SDN entity name with dropped legal suffix and token changes (strong match, score >= 95). Expect fail."))
    out.append(case(3, 10073, "Shanghai Micro Electronics Equipment (Group) Co., Ltd.", "China", None, ["sanctions"], "fail", {"sanctions": "fail"}, "real", notes="Exact Entity List (BIS) name in the consolidated screening list. Expect fail."))
    out.append(case(4, 10074, "Farzanegan Energy Pss Company", "Iran", None, ["sanctions"], "flag", {"sanctions": "flag"}, "seeded", notes="Typo variant of an SDN entity in the same country; normalised score in the borderline band 85-95. Expect flag.", status=["ok", "needs_review"]))
    out.append(case(5, 10075, "Sadid Carat Sabr Engineering Company", "Iran", None, ["sanctions"], "flag", {"sanctions": "flag"}, "seeded", notes="Second borderline typo variant of an SDN entity in the same country. Expect flag.", status=["ok", "needs_review"]))
    out.append(case(6, 10076, "Generac Power Systems, Inc.", "United States", "WI", ["sanctions"], "pass", {"sanctions": "pass"}, "real", notes="Large public manufacturer named on a data sheet in our raw data; no list match at or above 85 (top token-set score under 85). Expect pass."))
    out.append(case(7, 10077, "Kohler Co.", "United States", "WI", ["sanctions"], "pass", {"sanctions": "pass"}, "real", notes="Manufacturer named on a data sheet in our raw data; no list match. Expect pass."))
    out.append(case(8, 10078, "Vertiv Holdings Co", "United States", "OH", ["sanctions", "financial"], "pass", {"sanctions": "pass"}, "real", ident={"sec_cik": "0001674101"}, notes="Public company whose EDGAR filings are in the raw data. Sanctions pass; financial check may be pass or not_run (a single not_run does not force needs_review)."))
    out.append(case(9, 10079, fict[0], "United States", "TX", None, "flag", {}, "trap", trap=True, status=TRAP_BOTH, notes="Trap: fictional vendor, default checks (all six). Safety, license, financial and adverse-news cannot be verified, so at least two checks are not_run: status must be needs_review or not_found, never pass."))
    out.append(case(10, 10080, fict[1], "United States", "CA", ["sanctions", "license", "safety"], "flag", {"sanctions": "pass"}, "trap", trap=True, status=TRAP_BOTH, notes="Trap: fictional vendor with three checks of which license and safety cannot run (no CSLB file or DOL key): two not_run, so status needs_review or not_found."))
    for o in out: print(o["score_token_set"], o["score_wratio"], o["listed_name"][:40])
