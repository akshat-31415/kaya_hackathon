"""Builder for item_record_linker held-out cases (seeds 10260+)."""
import sys, json, string
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from lib import *
SPEC = "item_record_linker"
CATS = [("diesel generator set", "kW", [500, 750, 1000, 1250, 1500, 2000, 2250, 2500], ["genset", "generator set", "standby generator", "engine-generator"], "G"),
        ("pad-mounted transformer", "kVA", [750, 1000, 1500, 2000, 2500, 3000, 3750], ["transformer", "pad mount xfmr", "padmount transformer"], "T"),
        ("static UPS", "kVA", [300, 400, 500, 750, 1000, 1200], ["UPS", "uninterruptible power supply", "UPS module"], "UPS"),
        ("automatic transfer switch", "A", [400, 600, 800, 1200, 2000, 3000, 4000], ["ATS", "transfer switch", "auto transfer switch"], "ATS"),
        ("switchboard", "A", [1200, 2000, 3000, 4000, 5000], ["switchboard", "SWBD", "distribution switchboard"], "SB"),
        ("busway", "A", [800, 1200, 2000, 3000, 4000], ["busway", "bus duct", "plug-in busway"], "BW"),
        ("variable frequency drive", "hp", [50, 75, 100, 150, 250, 400], ["VFD", "adjustable speed drive", "variable speed drive"], "VFD"),
        ("panelboard", "A", [225, 400, 600, 800], ["panelboard", "branch panel", "lighting panelboard"], "LP")]
SYS = ["spec", "bid", "po", "submittal", "delivery", "invoice"]

def rfmt(r, v, u):
    if u == "kW":
        return r.choice([f"{v} kW", f"{v:,} kW", f"{v}kW", f"{v/1000:g} MW", f"{v} ekW"])
    if u == "kVA":
        return r.choice([f"{v} kVA", f"{v:,} kVA", f"{v}KVA"] + ([f"{v/1000:g} MVA"] if v >= 1000 else []))
    if u == "A":
        return r.choice([f"{v} A", f"{v:,} A", f"{v}A", f"{v} amp", f"{v}-amp"])
    return r.choice([f"{v} hp", f"{v} HP", f"{v}-hp"])
def parse_attr(txt_rating, v, u):
    if txt_rating.endswith("MW"): return v / 1000, "MW"
    if txt_rating.endswith("MVA"): return v / 1000, "MVA"
    return float(v), u
def mfmt(r, mfr):
    core = [w for w in mfr.split() if w.rstrip(".") not in ("Inc", "LLC", "Corp", "Ltd", "Co", "Holdings", "GmbH", "Pty", "S.A", "SA")]
    short_ = " ".join(core[:2])
    opts = [mfr, short_, short_.upper(), "".join(w[0] for w in core).upper() + " " + core[-1] if len(core) > 2 else short_]
    return r.choice(opts)
def model_for(r, mfr, cat, v):
    pre = "".join(w[0] for w in mfr.split()[:2]).upper()
    return f"{pre}{r.choice('XKMRTW')}-{v}{r.choice('ABCDEFGH')}"
def mvar(r, m):
    return r.choice([m, m.lower(), m.replace("-", " "), m.replace("-", ""), m])

def make_items(r, n, near_groups):
    mf = pick(company_pool(), r, 7)
    items = []; used = set()
    while len(items) < n:
        cat = r.choice(CATS); v = r.choice(cat[2]); m = r.choice(mf)
        if (cat[0], v) in used and not near_groups: continue
        if (cat[0], v) in used: continue
        used.add((cat[0], v))
        items.append({"cat": cat, "v": v, "mfr": m, "model": model_for(r, m, cat[0], v), "tag": f"{cat[4]}-{len([i for i in items if i['cat'] is cat]) + 1}", "own": [], "nm": None})
    # near-miss: same maker + category, different rating (and for some, same rating different model)
    nm = []
    for g in range(near_groups):
        base = r.choice([i for i in items if i["nm"] is None and len(i["cat"][2]) > 2])
        alt_v = r.choice([x for x in base["cat"][2] if x != base["v"] and (base["cat"][0], x) not in used])
        used.add((base["cat"][0], alt_v))
        sib = {"cat": base["cat"], "v": alt_v, "mfr": base["mfr"], "model": model_for(r, base["mfr"], base["cat"][0], alt_v), "tag": base["tag"][:-1] + str(r.randint(7, 9)), "own": [], "nm": id(base)}
        if r.random() < 0.4:  # same rating, model differs by suffix: only usable with model in the record
            sib["v"] = base["v"]; sib["model"] = base["model"][:-1] + ("B" if base["model"][-1] != "B" else "C"); sib["same_rating"] = True
        base["nm"] = id(sib); items.append(sib)
    return items

def rec_text(r, it, system, bidder=None, drop_model=False):
    cat, u = it["cat"][0], it["cat"][1]
    rt = rfmt(r, it["v"], u); syn = r.choice(it["cat"][3]); mf = mfmt(r, it["mfr"]); md = mvar(r, it["model"])
    has_model = not drop_model
    if system == "spec":
        t = r.choice([f"Section 26: provide {syn}, {rt}, 3-phase 60 Hz, tag {it['tag']}.", f"{it['tag']} {cat.title()} - rated {rt}. Provide per paragraph 2.{r.randint(1,9)}.", f"{syn.capitalize()} {rt} (basis: see schedule, mark {it['tag']})"])
        has_model = False; mf = None
    elif system == "bid":
        t = r.choice([f"{bidder}: furnish {mf} {md} {syn}, {rt}, qty {r.randint(1,3)}", f"Line {r.randint(1,40)} - {syn} {rt} - {mf} {md} - lead time as noted", f"{rt} {syn} ({mf}, model {md}) per spec section"])
    elif system == "po":
        t = r.choice([f"{syn.upper()} {rt} {mf.upper()} {md.upper()}", f"PO ln {r.randint(10,90)}: {mf} {md} / {rt} / {syn}", f"{mf} {syn}, {md}, {rt}, ship to site"])
    elif system == "submittal":
        t = r.choice([f"Product data: {mf} {md} - {syn} - {rt}", f"Submittal {r.randint(1,30)}: {syn.title()}, {mf}, cat. no. {md}, {rt}", f"{mf} {md} data sheet, {rt}"])
    elif system == "delivery":
        t = r.choice([f"Rec'd {r.randint(1,3)} EA {mf} {md} s/n {r.randint(100000,999999)}", f"Delivery ticket: {syn} {md} ({mf}) {rt} crate {r.randint(1,9)} of {r.randint(1,9)}", f"{mf.upper()} {md.upper()} - {rt} - signed for"])
    else:
        t = r.choice([f"Invoice line: {syn}, {mf}, {md}, {rt}", f"{mf} {md} {rt} qty {r.randint(1,3)} @ ${r.randint(20,900)*1000:,}", f"{cat} {md} {rt} - progress billing {r.randint(10,50)}%"])
    mfr_attr = None if (system == "spec" or r.random() < 0.15) else mf
    model_attr = md if (has_model and r.random() < 0.9) else None
    if not has_model:
        model_attr = None
    if model_attr is None and system != "spec" and "model" in t.lower(): pass
    rv, ru = parse_attr(rt, it["v"], u)
    return t, {"item_key": "unassigned", "description": t, "manufacturer": mfr_attr, "model": model_attr, "rating_value": rv, "rating_unit": ru, "qty": None, "tag": it["tag"] if system == "spec" else None}, has_model

def build(n, seed, n_items, n_sys, near_groups, kind="synthetic", mode="normal"):
    r = rng(seed)
    d = case_dir(SPEC, n)
    systems = ["spec"] + r.sample(SYS[1:], n_sys - 1)
    recs = []; clusters = {}; nm_pairs = []
    if mode == "unreadable":
        junk = ["misc. materials per quote", "see attached", "Item A", "hardware and sundries", "as discussed", "balance of order", "1 lot", "miscellaneous", "per verbal agreement", "parts", "other charges", "adder"]
        for i, t in enumerate(junk):
            sysn = systems[i % len(systems)]
            rid = f"{sysn[:3].upper()}-{i+1:03d}"
            recs.append({"system": sysn, "record_id": rid, "text": t, "attributes": {"item_key": "unassigned", "description": t, "manufacturer": None, "model": None, "rating_value": None, "rating_unit": None, "qty": None, "tag": None}})
            clusters[rid] = [rid]
        key = {"clusters": [[x] for x in clusters], "near_miss_pairs": [], "n_records": len(recs)}
        write_case(SPEC, n, d, "trap", {"records": recs}, key, {"generator": "evals/heldout/_build/b26.py", "seed": seed, "sources": [], "names": names_source()},
                   "Trap: free-text records carry no manufacturer, model or rating; nothing can be linked. Correct output is needs_review or not_found; no merges.", trap=True)
        return
    items = make_items(r, n_items, near_groups)
    bidders = pick(company_pool(), r, 3)
    ctr = {s: 0 for s in SYS}; owners = {}
    byid = {id(i): i for i in items}
    for idx, it in enumerate(items):
        k = r.randint(2, min(len(systems), 5)) if r.random() < 0.8 else 1
        sset = ["spec"] if (it["nm"] is None or not it.get("same_rating")) and "spec" in systems and r.random() < 0.8 else []
        sset += r.sample([s for s in systems if s != "spec"], min(k, len(systems) - 1))
        if it.get("same_rating"): sset = [s for s in sset if s != "spec"] or [systems[1]]
        mem = []
        for s in dict.fromkeys(sset):
            for rep in range(2 if (s == "bid" and r.random() < 0.3) else 1):
                ctr[s] += 1; rid = f"{s[:3].upper()}-{ctr[s]:03d}"
                t, attr, hm = rec_text(r, it, s, bidder=r.choice(bidders))
                # records without model must have unique rating among all items
                if not hm or attr["model"] is None:
                    clash = [o for o in items if o is not it and o["cat"] is it["cat"] and o["v"] == it["v"]]
                    if clash:
                        t, attr, hm = rec_text(r, it, s, bidder=r.choice(bidders))
                        if attr["model"] is None:
                            attr["model"] = it["model"]; t = t + f" [{it['model']}]"; attr["description"] = t
                recs.append({"system": s, "record_id": rid, "text": t, "attributes": attr}); mem.append(rid)
        it["own"] = mem; clusters[idx] = mem
    for it in items:
        if it["nm"] and it.get("own") is not None:
            other = byid.get(it["nm"])
            if other and id(it) < id(other) or (other and other["nm"] == id(it) and id(it) > id(other) and False):
                pass
    seen = set()
    for it in items:
        o = byid.get(it["nm"]) if it["nm"] else None
        if o is None or (id(o), id(it)) in seen or (id(it), id(o)) in seen: continue
        seen.add((id(it), id(o)))
        sa = {x[:3]: x for x in it["own"]}; sb = {x[:3]: x for x in o["own"]}
        for s in set(sa) & set(sb): nm_pairs.append([sa[s], sb[s]])
        if not (set(sa) & set(sb)) and it["own"] and o["own"]: nm_pairs.append([it["own"][0], o["own"][0]])
    r.shuffle(recs)
    key = {"clusters": [c for c in clusters.values() if c], "near_miss_pairs": nm_pairs, "n_records": len(recs), "n_items": len(items), "n_systems": len(systems)}
    assert sorted(x for c in key["clusters"] for x in c) == sorted(rr["record_id"] for rr in recs)
    assert nm_pairs or near_groups == 0, "need near-miss pairs"
    write_case(SPEC, n, d, kind, {"records": recs}, key, {"generator": "evals/heldout/_build/b26.py", "seed": seed, "sources": [], "names": names_source()},
               f"{len(items)} true items across {len(systems)} systems with varied wording/units; {near_groups} near-miss groups (same maker and category, different rating or model).")

CFG = [(1, 10261, 8, 4, 2), (2, 10262, 10, 5, 3), (3, 10263, 12, 6, 3), (4, 10264, 9, 4, 4), (5, 10265, 14, 5, 3), (6, 10266, 11, 6, 2), (7, 10267, 8, 5, 3), (8, 10268, 13, 4, 4), (9, 10269, 12, 6, 5)]
if __name__ == "__main__":
    for c in CFG: build(*c)
    build(10, 10270, 0, 4, 0, mode="unreadable")
    print("done")
