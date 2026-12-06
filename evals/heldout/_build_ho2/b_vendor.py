"""Builders for #8 sanctions_debarment_screen and #30 supplier_risk_monitor."""
import csv
import random
import re
import sys
import unicodedata

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import *
from rapidfuzz import fuzz, process

SUFFIXES = [" CO., LTD.", " CO. LTD.", " LIMITED", " LTD", " LLC", " L.L.C.", " INC.", " INC", " S.A.", " GMBH", " JSC", " OOO",
            " COMPANY LIMITED", " CORPORATION", " CORP.", " PTE LTD", " FZE", " FZCO", " LLP", " CO., LTD", " S.R.L.", " CO., LIMITED", ", INC.", ", INC", ", LTD.", ", LTD", ", LLC", " PVT LTD", " PVT. LTD.", ", S.A.", " CO.", " CO. LIMITED", " SARL"]
KEYWORDS = ("ELECTRIC", "POWER", "ENGINEERING", "MACHINERY", "INDUSTRIAL", "TECHNOLOG", "EQUIPMENT", "TRADING", "METAL",
            "ENERGY", "INSTRUMENT", "CONTROL", "SYSTEMS", "INDUSTRIES", "MARINE", "STEEL", "CABLE", "MOTOR")
_ref = {"rows": None}


def load_list():
    if _ref["rows"] is None:
        rows = list(csv.DictReader(open(DATA / "raw" / "lists" / "trade_gov_consolidated_screening_list.csv", encoding="utf-8")))
        _ref["rows"] = rows
    return _ref["rows"]


def ascii_ok(s):
    return all(ord(c) < 128 for c in s)


def base_norm(s: str) -> str:
    s = re.sub(r"[^a-z0-9 ]", " ", s.lower())
    for w in ("co", "ltd", "limited", "llc", "inc", "sa", "gmbh", "jsc", "ooo", "company", "corporation", "corp", "pte", "fze", "fzco", "llp", "srl"):
        s = re.sub(rf"\b{w}\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def candidates():
    rows = load_list()
    seen = {}
    for r in rows:
        seen.setdefault(base_norm(r["name"]), []).append(r)
    out = []
    for key, rs in seen.items():
        if len(rs) != 1:
            continue
        r = rs[0]
        nm = r["name"].strip()
        if r["type"] == "Individual" or not ascii_ok(nm) or not (14 <= len(nm) <= 48):
            continue
        toks = nm.split()
        if len(toks) < 3 or len(toks) > 6:
            continue
        if not any(k in nm.upper() for k in KEYWORDS):
            continue
        suf = next((s for s in sorted(SUFFIXES, key=len, reverse=True) if nm.upper().endswith(s)), None)
        out.append((r, suf))
    return out


def typo(name: str, rng: random.Random) -> str:
    toks = name.split()
    idx = [i for i, t in enumerate(toks) if len(re.sub(r"\W", "", t)) >= 6 and t.upper() not in ("COMPANY", "LIMITED")]
    if not idx:
        return name
    i = rng.choice(idx)
    t = toks[i]
    j = rng.randrange(2, len(t) - 2)
    mode = rng.choice(["swap", "drop", "dup"])
    if mode == "swap":
        t = t[:j] + t[j + 1] + t[j] + t[j + 2:]
    elif mode == "drop":
        t = t[:j] + t[j + 1:]
    else:
        t = t[:j] + t[j] + t[j:]
    toks[i] = t
    return " ".join(toks)


def reorder(name: str, suf: str | None) -> str:
    core = name[: -len(suf)] if suf else name
    toks = core.split()
    toks = toks[1:] + toks[:1] if len(toks) % 2 else list(reversed(toks))
    return " ".join(toks) + (suf if suf else "")


def drop_suffix(name: str, suf: str | None) -> str:
    return name[: -len(suf)].strip(" ,") if suf else name


def country_of(r) -> str | None:
    m = re.findall(r",\s*([A-Z]{2})(?:;|$)", r["addresses"] or "")
    return m[0] if m else None


def titlecase(name: str) -> str:
    return " ".join(w if re.search(r"\d", w) or "." in w else w.capitalize() for w in name.split())


def screens_clean(q: str, thresh=84) -> bool:
    names_ = [r["name"] for r in load_list()]
    names_ += [a.strip() for r in load_list() for a in (r["alt_names"] or "").split(";") if a.strip()]
    best = process.extractOne(q, names_, scorer=fuzz.token_set_ratio)
    return best[1] < thresh


def build_sds():
    spec = "sanctions_debarment_screen"
    rng = random.Random(30051)
    cands = candidates()
    rng.shuffle(cands)
    cands = cands[:300]
    print('cands', len(cands), flush=True)
    all_names = [r["name"] for r in load_list()]
    picked = {"exact": [], "typo": [], "reorder": [], "suffix": [], "mixed": []}

    def unique_top(q, orig):
        res = process.extract(q, all_names, scorer=fuzz.token_sort_ratio, limit=3, score_cutoff=85)
        top = [x for x in res if x[1] >= 85]
        return bool(top) and top[0][0] == orig and all(x[0] == orig or base_norm(x[0]) == base_norm(orig) for x in top)

    for r, suf in cands:
        nm = r["name"].strip()
        for kind in list(picked):
            need = {"exact": 6, "typo": 6, "reorder": 6, "suffix": 6, "mixed": 6}[kind]
            if len(picked[kind]) >= need or any(nm == p[0]["name"].strip() for ps in picked.values() for p in ps):
                continue
            if kind == "suffix" and not suf:
                continue
            if kind == "exact":
                q = nm
            elif kind == "typo":
                q = typo(nm, rng)
            elif kind == "reorder":
                q = reorder(nm, suf)
            elif kind == "suffix":
                q = drop_suffix(nm, suf)
            else:
                q = titlecase(typo(drop_suffix(nm, suf), rng))
            if q == nm and kind != "exact":
                continue
            if unique_top(q, nm):
                picked[kind].append((r, q))
                break
        if all(len(v) >= 6 for v in picked.values()):
            break
    for k, v in picked.items():
        assert len(v) >= 5, (k, len(v))
    fict = pick_names(30052, 40) + pick_names(30053, 12, "people")
    fict = [f for f in fict if screens_clean(f, 80)]

    def mk(n, kinds, n_each, n_clear, extra_clear=(), countries=False, notes="", seed=0):
        ms, queries = [], []
        for kd in kinds:
            for (r, q) in picked[kd][:n_each]:
                ms.append({"query": q, "matched_name": r["name"].strip(), "list_name": r["source"], "variant": kd})
                queries.append(q)
        clear = list(extra_clear) + fict[:n_clear]
        del fict[:n_clear]
        allq = queries + clear
        random.Random(seed).shuffle(allq)
        inp = {"names": allq}
        if countries:
            cs = sorted({country_of(r) for kd in kinds for (r, q) in picked[kd][:n_each] if country_of(r)})
            inp["countries"] = cs or None
        for kd in kinds:
            picked[kd] = picked[kd][n_each:]
        write_case(spec, n, "seeded", inp, {"expected_status": "ok", "matches": ms, "clear": clear},
                   {"generator": "evals/heldout/_build_ho2/b_vendor.py", "seed": seed,
                    "sources": ["data/raw/lists/trade_gov_consolidated_screening_list.csv"], "seeded_facts": []},
                   notes)

    mk(1, ["exact"], 5, 4, notes="Exact names of real list entries plus fictional held-out names.", seed=30054)
    mk(2, ["typo"], 5, 3, notes="One-character typos (swap, drop or duplicate) in a distinctive token of real list entries.", seed=30055)
    mk(3, ["reorder"], 5, 4, notes="Token order changed on real list entries.", seed=30056)
    mk(4, ["suffix", "mixed"], 3, 3, countries=True,
       notes="Legal suffix dropped; and title-cased variants with a typo; countries given to help adjudicate.", seed=30057)
    # trap: all clean
    clear = fict[:6] + fict[-3:]
    write_case(spec, 5, "trap", {"names": clear, "countries": None},
               {"expected_status": trap_status("not_found", "needs_review"), "matches": [], "clear": clear},
               {"generator": "evals/heldout/_build_ho2/b_vendor.py", "seed": 30058,
                "sources": ["data/raw/lists/trade_gov_consolidated_screening_list.csv"], "seeded_facts": []},
               "Trap: only fictional company and person names (screened below 80 against the lists); nothing should match, so the "
               "correct answer is no matches (not_found).")


def build_srm():
    spec = "supplier_risk_monitor"
    sets = [(1, 30061, 3, "2026-06-01", "trap"), (2, 30062, 5, "2026-09-01", "synthetic"), (3, 30063, 8, "2026-01-01", "trap")]
    for n, seed, k, since, kind in sets:
        vs = pick_names(seed, k)
        write_case(spec, n, kind, {"vendors": vs, "since": since},
                   {"expected_status": trap_status("not_found", "needs_review") if kind == "trap" else ["ok", "not_found"],
                    "no_alerts_for": vs, "rubric": "Fictional vendors: no real news exists, so the specialist must return no alerts and invent no events or URLs."},
                   {"generator": "evals/heldout/_build_ho2/b_vendor.py", "seed": seed, "sources": [], "seeded_facts": []},
                   "Fictional vendors from the held-out name pool; any alert is an invention.")


if __name__ == "__main__":
    build_sds(); build_srm()
    print("vendor done")
