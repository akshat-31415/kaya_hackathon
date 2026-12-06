"""check_all: validate every WP-HO1 case. Usage: check_all.py [MODELS_PATH]  (dir that contains kaya/specialists/...; default wp-0m worktree)."""
import sys, os, json, re, glob, importlib, csv, collections
from pathlib import Path
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
MODELS = sys.argv[1] if len(sys.argv) > 1 else "/home/atul-boyal/Projects/KayaAIHackathon/kaya-wp-0m"
sys.path.insert(0, MODELS)
from lib import *
SPECS = list(ABBR)
REQ = {
 "lead_time_predictor": ["category", "published_value_weeks", "excluded_source_url"],
 "vendor_discovery": ["rubric", "category", "region"],
 "vendor_prequalification": ["overall"],
 "product_equivalents_finder": ["alternatives"],
 "bid_leveling": ["exclusions", "base_totals", "leveled_totals", "award"],
 "submittal_compliance": ["items", "wrong_product"],
 "schedule_delivery_risk": ["critical_items", "milestone_impacts"],
 "expediting_tracker": ["final_promised", "slips", "restart_after_message"],
 "item_record_linker": ["clusters", "near_miss_pairs"],
 "price_escalation_analyzer": ["verdict", "justified_pct", "justified_amount", "series_id"],
}
norm = lambda s: re.sub(r"\s+", " ", s or "")
def doc_text(case_dir: Path, rel: str) -> str:
    p = case_dir / rel
    if not p.exists(): raise FileNotFoundError(rel)
    ext = p.suffix.lower()
    if ext == ".pdf": return pdf_text(p)
    if ext == ".xlsx": return xlsx_text(p)
    if ext in (".csv", ".txt", ".json"): return p.read_text()
    if ext == ".png":
        f = PNGTEXT / (case_dir.name + "__" + p.name + ".txt")
        return f.read_text() if f.exists() else ""
    return ""
def doc_paths(inp):
    out = []
    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get("path"), str): out.append(x["path"])
            for v in x.values(): walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
    walk(inp); return out

def check_case(spec, cdir, case, errs):
    cid = case["case_id"]; key = case["answer_key"]; inp = case["input"]
    def err(m): errs.append(f"{cid}: {m}")
    if case.get("split") != "heldout": err("split")
    if not re.fullmatch(rf"{ABBR[spec]}_ho_\d{{3}}", cid): err("case_id format")
    if case.get("specialist") != spec or case["kind"] not in ("seeded", "real", "trap", "synthetic"): err("specialist/kind")
    for f in ("provenance", "notes"):
        if not case.get(f): err("missing " + f)
    if int(case["provenance"].get("seed", 0)) < 10000: err("seed<10000")
    es = key.get("expected_status")
    if es is None: err("no expected_status")
    is_trap = bool(case.get("trap"))
    if is_trap != (es not in ("ok",) and "ok" not in (es if isinstance(es, list) else [es])): err(f"trap flag vs expected_status {es}")
    if is_trap and case["kind"] != "trap": err("trap kind")
    for f in REQ[spec]:
        if f not in key: err("answer_key missing " + f)
    # Input validation against the frozen model
    try:
        mod = importlib.import_module(f"kaya.specialists.{spec}.models")
        mod.Input.model_validate(inp)
    except Exception as e:
        err(f"Input validation: {str(e)[:200]}")
    # docs exist
    texts = {}
    for rel in doc_paths(inp):
        try: texts[rel] = norm(doc_text(cdir, rel))
        except Exception as e: err(f"doc {rel}: {e}")
    alltext = " ".join(texts.values())
    prov = case["provenance"]
    for f in prov.get("seeded_facts", []):
        if norm(f) not in alltext: err(f"seeded fact not in docs: {f[:50]}")
    for pat in prov.get("absent_patterns", []):
        if re.search(pat, alltext, re.I): err(f"absent pattern present: {pat}")
    # per-specialist checks
    if spec == "bid_leveling":
        titles = {d["title"]: d["path"] for d in inp["bids"]}
        for e in key["exclusions"]:
            if e["bidder"] not in key["base_totals"] and e["bidder"] not in key["leveled_totals"]: err("exclusion for unknown bidder")
            t = texts.get(titles.get(f"Bid from {e['bidder']}"), "")
            if norm(e["text_contains"]) not in t: err(f"exclusion text not in {e['bidder']} doc: {e['text_contains'][:40]}")
        if set(key["base_totals"]) != set(key["leveled_totals"]): err("totals keys")
        if key["award"] not in key["leveled_totals"] or min(key["leveled_totals"], key=key["leveled_totals"].get) != key["award"]: err("award not lowest leveled")
        for b, v in key["leveled_totals"].items():
            plug = sum(a["amount"] for a in key["adjustments"] if a["bidder"] == b)
            if abs(key["base_totals"][b] + plug - v) > 0.02: err("leveled != base + plugs")
    if spec == "item_record_linker":
        ids = [r["record_id"] for r in inp["records"]]
        flat = [x for c in key["clusters"] for x in c]
        if sorted(flat) != sorted(ids): err("clusters do not partition records")
        where = {x: i for i, c in enumerate(key["clusters"]) for x in c}
        for a, b in key["near_miss_pairs"]:
            if where[a] == where[b]: err("near-miss pair inside a cluster")
        if not is_trap and not key["near_miss_pairs"]: err("no near-miss pairs")
    if spec == "expediting_tracker":
        ids = [m["message_id"] for m in inp["messages"]]
        if len(set(ids)) != len(ids): err("duplicate message ids")
        if not (0 <= key["restart_after_message"] < len(ids)): err("restart idx")
        for s in key["slips"]:
            if s["flag_on_message_id"] not in ids: err("slip message id")
        for u in key.get("updates", []):
            if u["message_id"] not in ids: err("update message id")
        poset = {f"{p['po_number']}|{l['line']}" for p in inp["pos"] for l in p["lines"]}
        if set(key["final_promised"]) != poset: err("final_promised keys")
        if not is_trap and not key["slips"]: err("no slips in normal case")
        ts = [m["received_at"] for m in inp["messages"]]
        if ts != sorted(ts): err("messages not chronological")
    if spec == "schedule_delivery_risk":
        rows = list(csv.reader(open(cdir / inp["schedule"]["path"])))
        n = len(rows) - 1
        if not (80 <= n <= 150): err(f"schedule rows {n}")
        ids = {r[0] for r in rows[1:]}
        for m in inp["milestones"]:
            if m not in ids: err("milestone not in schedule")
        if not is_trap:
            if not (2 <= len(key["critical_items"]) <= 5): err("critical items count")
            keys = {r[4] for r in rows[1:] if r[4]}
            for k in key["critical_items"]:
                if k not in keys: err("critical item not in schedule")
            if sum(1 for v in key["milestone_impacts"].values() if v > 0) < 1: err("no milestone impact")
    if spec == "price_escalation_analyzer":
        ct = key.get("clause_terms")
        if ct:
            t = alltext
            if texts and not t.strip(): pass  # PNG: checked via pngtext below
            from b29 import mname
            for must in (mname(ct["base_period"]), f"{ct['adjustable_share_pct']:g}"):
                if must not in t: err(f"clause term not in clause text: {must}")
    if spec == "lead_time_predictor":
        urls = {r["source_url"] for r in csv.DictReader(open(INPUTS / "lead_time_reference.csv"))}
        u = key["excluded_source_url"]
        if u is not None:
            if u not in urls: err("excluded url not in reference csv")
            if case.get("eval_env", {}).get("KAYA_LEADTIME_EXCLUDE_URLS") != u: err("eval_env mismatch")
        elif "eval_env" in case: err("eval_env without excluded url")
    if spec == "submittal_compliance":
        reqs = {r["req_id"] for r in (inp.get("requirements") or [])}
        if {i["req_id"] for i in key["items"]} != reqs: err("key items vs requirements")
        sts = collections.Counter(i["status"] for i in key["items"])
        if not is_trap and not (sts["complies"] and sts["deviates"] and sts["missing"]): err(f"status mix {dict(sts)}")
    if spec == "product_equivalents_finder":
        reqs = {r["req_id"] for r in inp["requirements"]}
        for a in key["alternatives"]:
            if set(a["per_requirement"]) != reqs: err("per_requirement ids")
            if a["source_path"] and not (cdir / a["source_path"]).exists(): err("source_path missing")
            t = norm(doc_text(cdir, a["source_path"])) if a["source_path"] else ""
            if not any(m.lower() in t.lower() for m in a["model_aliases"]): err(f"model not in source: {a['model']}")
    if spec == "vendor_prequalification":
        pass
    return is_trap

if __name__ == "__main__":
    errs = []; stats = {}
    for spec in SPECS:
        dirs = sorted((HELD / spec).glob(f"{ABBR[spec]}_ho_*"))
        kinds = collections.Counter(); traps = 0; fmts = collections.Counter()
        for d in dirs:
            case = json.load(open(d / "case.json"))
            traps += check_case(spec, d, case, errs); kinds[case["kind"]] += 1
            for f in (d / "docs").glob("*") if (d / "docs").exists() else []: fmts[f.suffix] += 1
        stats[spec] = {"cases": len(dirs), "traps": traps, "kinds": dict(kinds), "doc_formats": dict(fmts)}
        if len(dirs) != 10: errs.append(f"{spec}: {len(dirs)} cases (need 10)")
        if traps < 1: errs.append(f"{spec}: no trap")
    print("models path:", MODELS)
    for s, v in stats.items(): print(f"{s:28s} {v}")
    print("ERRORS:", len(errs))
    for e in errs[:80]: print(" ", e)
    sys.exit(1 if errs else 0)
