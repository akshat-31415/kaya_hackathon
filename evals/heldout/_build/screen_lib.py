import csv, re, sys, pickle
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from lib import *
from rapidfuzz import fuzz, process
csv.field_size_limit(10**9)
SUF = {"INC","LLC","CORP","CO","LTD","GMBH","SA","PLC","LP","LLP","COMPANY","CORPORATION","LIMITED","PTY","SRL","AG","BV","NV","OOO","JSC","OJSC","FZE","FZCO","PJSC","LTDA","SDN","BHD","PVT","PRIVATE","AB","AS","OY","SPA","THE"}
def norm(s):
    s = re.sub(r"[^A-Z0-9 ]+", " ", s.upper().replace("&", " AND "))
    return " ".join(t for t in s.split() if t not in SUF)
def load():
    cache = BUILD / "lists_cache.pkl"
    if cache.exists(): return pickle.load(open(cache, "rb"))
    ents = []  # (norm name, raw name, list, id, country, kind)
    with open(RAW/"lists"/"ofac_sdn.csv", newline="", encoding="utf-8", errors="ignore") as f:
        for r in csv.reader(f):
            if len(r) < 4: continue
            ents.append((norm(r[1]), r[1], "SDN", r[0], r[3].strip(), r[2].strip(), r[11] if len(r) > 11 else ""))
    with open(RAW/"lists"/"trade_gov_consolidated_screening_list.csv", newline="", encoding="utf-8", errors="ignore") as f:
        for r in csv.DictReader(f):
            nm = r["name"]; src = r["source"].split(" - ")[0]
            ents.append((norm(nm), nm, src, r["_id"], (r["addresses"].split(", ")[-1][:2] if r["addresses"] else ""), r["type"], r["programs"]))
            for a in (r.get("alt_names") or "").split(";"):
                if a.strip(): ents.append((norm(a), a.strip(), src + " (alias)", r["_id"], "", r["type"], r["programs"]))
    pickle.dump(ents, open(cache, "wb")); return ents
ENTS = load(); NAMES = [e[0] for e in ENTS]
def best(name, n=3):
    q = norm(name)
    out = process.extract(q, NAMES, scorer=fuzz.token_set_ratio, limit=n)
    res = []
    for nm, sc, i in out:
        e = ENTS[i]; res.append((round(sc, 1), round(fuzz.WRatio(q, nm), 1), round(fuzz.token_sort_ratio(q, nm), 1), e[1], e[2], e[4]))
    return res
