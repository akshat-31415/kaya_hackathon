"""Builder for schedule_delivery_risk held-out cases (seeds 10240+). Own CPM (networkx) from scratch."""
import sys, json, csv, datetime as dt
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from lib import *
import networkx as nx

SPEC = "schedule_delivery_risk"
EQUIP = [("MV switchgear lineup", "15 kV", 1), ("Pad-mounted transformer", "2500 kVA", 2), ("Low-voltage switchboard", "4000 A", 2),
         ("Busway run", "3000 A", 3), ("Power distribution unit", "500 kVA", 4), ("Diesel generator set", "2000 kW", 3),
         ("Paralleling switchgear", "480 V", 1), ("UPS module", "800 kVA", 4), ("Battery cabinet string", "600 V DC", 4),
         ("Automatic transfer switch", "3000 A", 2), ("Static transfer switch", "800 A", 2), ("Remote power panel", "225 A", 6),
         ("Generator fuel storage tank", "30000 gal", 1), ("Load bank", "2000 kW", 1), ("EPMS metering gateway", "", 2), ("Grounding bus bar kit", "", 1)]
WS = [("MV", ["Utility interface", "MV cable", "Ring bus"]), ("LV", ["LV distribution", "Busway", "Panel"]), ("GEN", ["Generator", "Fuel", "Paralleling"]),
      ("UPS", ["UPS", "Battery", "Static switch"]), ("CTL", ["EPMS", "Controls", "Metering"])]
PRE = ["Layout and embeds", "Underground duct bank", "Conduit rough-in", "Cable tray install", "Equipment pad pour", "Pad cure", "Grounding grid", "Sleeves and firestopping", "Cable pulling", "Concrete housekeeping pad", "Seismic anchor install", "Cable terminations prep"]
POST = ["Terminate cables", "Megger and torque check", "Functional test", "Relay settings load", "Punch list", "Label and arc-flash label", "Factory tech startup", "Insulation resistance test", "Owner walkdown"]

def cpm(acts, preds, minstart=None):
    g = nx.DiGraph(); g.add_nodes_from(acts)
    for a, ps in preds.items():
        for p in ps: g.add_edge(p, a)
    order = list(nx.topological_sort(g))
    ES, EF = {}, {}
    for a in order:
        s = max([EF[p] for p in preds.get(a, [])] + [0, (minstart or {}).get(a, 0)])
        ES[a] = s; EF[a] = s + acts[a]
    return g, order, ES, EF

def backward(g, order, acts, EF, target):
    LF = {}
    for a in reversed(order):
        succ = list(g.successors(a))
        LF[a] = min([LF[s] - acts[s] for s in succ] + [target.get(a, max(EF.values()))]) if True else 0
    return LF

def gen_schedule(r, n_target, n_ws):
    acts, preds, name, ikey, items = {}, {}, {}, {}, []
    wsel = r.sample(WS, n_ws); eq = EQUIP[:]; r.shuffle(eq)
    cnt = [0]
    def add(nm, dur, pr, item=None):
        cnt[0] += 1; aid = f"A{cnt[0]*10:04d}"
        acts[aid] = dur; preds[aid] = list(dict.fromkeys(pr)); name[aid] = nm
        if item: ikey[aid] = item
        return aid
    ntp = add("Notice to proceed", 0, [])
    ws_done = []
    for wi, (wp, _) in enumerate(wsel):
        prev = ntp; mine = []
        for k in range(r.randint(3, 5)):
            prev = add(f"{wp}: {r.choice(PRE)}", r.randint(3, 18), [prev] + ([r.choice(ws_done_all)] if (ws_done_all := [x for x in acts if x != ntp and r.random() < 0.02]) else [])); mine.append(prev)
        n_items = r.randint(2, 4)
        tails = []
        for ii in range(n_items):
            e = eq.pop() if eq else EQUIP[ii]
            h = hashlib.sha1(f"{e[0]}{wi}{ii}{r.random()}".encode()).hexdigest()[:4]
            key = f"{re.sub('[^a-z0-9]+','-',e[0].lower()).strip('-')}-{re.sub('[^a-z0-9]+','-',e[1].lower()).strip('-') or 'na'}-{h}"
            extra = [r.choice(mine)] if r.random() < 0.6 else []
            setid = add(f"{wp}: Set {e[0]}" + (f" ({e[1]})" if e[1] else ""), r.randint(2, 9), [prev] + extra, key)
            items.append({"item_key": key, "description": e[0] + (f", {e[1]}" if e[1] else ""), "activity": setid, "ws": wp, "e": e})
            p2 = setid
            for k in range(r.randint(2, 4)):
                p2 = add(f"{wp}: {r.choice(POST)} - {e[0]}", r.randint(2, 12), [p2])
            tails.append(p2)
            prev = r.choice([setid, prev])
        done = add(f"{wp}: workstream complete", 0, tails + [prev]); ws_done.append(done)
    # filler activities until target
    while cnt[0] < n_target - 6:
        base = r.choice([a for a in acts if acts[a] > 0] or [ntp])
        add(r.choice(["Inspection hold point", "Coordination meeting block", "Owner review window", "Commissioning prep", "Temp power relocation", "Documentation turnover", "Fire alarm interface", "Roof penetration sealing", "Cx script review"]), r.randint(2, 10), [base])
    m1 = add("MS: Utility switchgear energized", 0, ws_done[:1] + [x for x in ws_done[1:2]])
    m2 = add("MS: Standby power ready for load test", 0, ws_done[1:] if len(ws_done) > 1 else ws_done)
    t = add("Integrated systems test", r.randint(8, 14), [m1, m2] + ws_done)
    m3 = add("MS: Integrated systems test complete", 0, [t])
    punch = add("Final punch list and turnover", r.randint(6, 12), [m3])
    m4 = add("MS: Substantial completion", 0, [punch])
    # sinks
    g = nx.DiGraph(); [g.add_edge(p, a) for a, ps in preds.items() for p in ps]
    for a in list(acts):
        if g.out_degree(a) == 0 if a in g else True:
            if a not in (m4,): preds[m4].append(a)
    return acts, preds, name, ikey, items, [m1, m2, m3, m4]

def build_one(n, seed, nact, nws, n_crit, n_absorb, with_updates=False, mode="normal"):
    r = rng(seed)
    for attempt in range(60):
        acts, preds, name, ikey, items, ms = gen_schedule(r, nact, nws)
        if not (80 <= len(acts) <= 150): continue
        g, order, ES, EF = cpm(acts, preds)
        LF = backward(g, order, acts, EF, {})
        # milestone EFs; float relative to project end
        flo = {a: LF[a] - EF[a] for a in acts}
        cand = [it for it in items]
        crit_c = [it for it in cand if flo[it["activity"]] <= 14]
        abs_c = [it for it in cand if flo[it["activity"]] >= 6]
        if len(crit_c) < n_crit or len(abs_c) < n_absorb + 1: continue
        r.shuffle(crit_c); chosen = crit_c[:n_crit]
        rest = [it for it in abs_c if it not in chosen]
        if len(rest) < n_absorb: continue
        absorb = rest[:n_absorb]
        impacts = r.sample(range(4, 45), n_crit)
        delays = {}
        for it, imp in zip(chosen, impacts):
            delays[it["item_key"]] = int(flo[it["activity"]]) + imp
        for it in absorb:
            delays[it["item_key"]] = r.randint(1, max(1, int(flo[it["activity"]]) - 2))
        # verify single-run impacts
        ok = True; indiv = {}
        for it in items:
            if it["item_key"] not in delays: continue
            need = ES[it["activity"]]; ms_ = {it["activity"]: need + delays[it["item_key"]]}
            _, _, ES2, EF2 = cpm(acts, preds, ms_)
            indiv[it["item_key"]] = max(EF2[m] - EF[m] for m in ms)
        crit_keys = [k for k, v in indiv.items() if v > 0]
        if set(crit_keys) != {it["item_key"] for it in chosen} or len(set(indiv[k] for k in crit_keys)) != len(crit_keys): continue
        break
    else:
        raise RuntimeError("could not build schedule")
    start = dt.date(2027, 1, 4) + dt.timedelta(days=r.randint(0, 200))
    d = case_dir(SPEC, n)
    sep = ";" if n % 2 == 0 else ","
    rows = [["activity_id", "name", "duration_days", "predecessors", "item_key"]]
    aids = list(acts)
    for a in aids:
        pr = preds[a]
        rows.append([a, name[a], acts[a], (sep + " " if sep == ";" else sep).join(pr), ikey.get(a, "")])
    if mode == "cycle":
        # introduce a cycle between two activities in the same chain
        chain = [a for a in aids if len(preds[a]) == 1 and acts[a] > 0]
        a1 = r.choice(chain[10:40]); a2 = preds[a1][0]
        rows[1 + aids.index(a2)][3] = (rows[1 + aids.index(a2)][3] + (sep if rows[1 + aids.index(a2)][3] else "") + a1).strip(sep + " ")
    if mode == "dangling":
        for i in range(3):
            a = r.choice([x for x in aids if preds[x]]); rows[1 + aids.index(a)][3] += (sep if rows[1 + aids.index(a)][3] else "") + f"A9{i}9{i}"
    (d / "docs" / "SYNTHETIC.txt").write_text(FOOTER + " (schedule.csv is synthetic; the footer is kept out of the CSV so it stays machine-readable)\n")
    with open(d / "docs" / "schedule.csv", "w", newline="") as f:
        csv.writer(f).writerows(rows)
    # POs
    vendors = pick(company_pool(), r, 6); po_lines = {}
    byv = {}
    for it in items:
        v = r.choice(vendors); byv.setdefault(v, []).append(it)
    pos = []; upd = []; pn = r.randint(4500100, 4509000)
    expected = {}
    for v, its in byv.items():
        pn += r.randint(1, 40); lines = []
        for li, it in enumerate(its, 1):
            need = start + dt.timedelta(days=ES[it["activity"]])
            if it["item_key"] in delays: eff = need + dt.timedelta(days=delays[it["item_key"]])
            else: eff = need - dt.timedelta(days=r.randint(3, 25))
            prom = eff
            if with_updates and it["item_key"] in delays and r.random() < 0.7 and not any(u["_k"] == it["item_key"] for u in upd):
                prom = eff - dt.timedelta(days=r.randint(10, 30)) if delays[it["item_key"]] > 0 else eff
                upd.append({"_k": it["item_key"], "po_number": f"PO-{pn}", "line": str(li * 10), "field": "promised_date", "old": prom.isoformat(), "new": eff.isoformat(), "message_id": f"<msg-{r.randint(1000,9999)}@{short(v)}-mail.example>"})
            lines.append({"line": str(li * 10), "item_key": it["item_key"], "description": it["description"], "qty": float(it["e"][2]), "unit_price": float(r.randint(8, 900) * 1000), "promised_date": prom.isoformat(), "need_date": need.isoformat()})
            expected[it["item_key"]] = (f"PO-{pn}", str(li * 10), eff, need)
        pos.append({"po_number": f"PO-{pn}", "vendor": {"name": v, "country": "US"}, "lines": lines})
    if mode == "dangling":
        for p in pos[:1]:
            p["lines"].append({"line": "990", "item_key": "spare-parts-kit-zz99", "description": "Spare parts kit", "qty": 1.0, "unit_price": 12000.0, "promised_date": (start + dt.timedelta(days=400)).isoformat(), "need_date": None})
    updates = None
    if with_updates and upd:
        updates = [{"updates": [{k: v for k, v in u.items() if k != "_k"} | {"evidence_id": None} for u in upd], "slips": [], "chase_emails": [], "state_version": len(upd)}]
    inp = {"schedule": {"path": "docs/schedule.csv", "title": "Electrical fit-out schedule"}, "project_start": start.isoformat(),
           "milestones": ms, "pos": pos, "updates": updates, "lead_times": None}
    # key: combined run
    minstart = {it["activity"]: (expected[it["item_key"]][2] - start).days for it in items if it["item_key"] in delays}
    _, _, ES3, EF3 = cpm(acts, preds, minstart)
    mimp = {m: int(EF3[m] - EF[m]) for m in ms}
    byk = {it["item_key"]: it for it in items}
    order_rank = sorted([k for k in delays], key=lambda k: (-indiv[k], -delays[k]))
    key = {"critical_items": [k for k in order_rank if indiv[k] > 0], "milestone_impacts": mimp,
           "item_milestone_impact_days": {k: int(indiv[k]) for k in order_rank}, "late_items_ranked": order_rank,
           "delay_days": {k: int(delays[k]) for k in order_rank}, "total_float_days": {k: int(flo[byk[k]["activity"]]) for k in order_rank},
           "activity_of_item": {k: byk[k]["activity"] for k in order_rank}, "milestone_baseline_finish_day": {m: int(EF[m]) for m in ms},
           "project_duration_days": int(max(EF.values())), "n_activities": len(acts)}
    trap = mode != "normal"
    if mode == "cycle": key["trap_reason"] = "circular predecessors in schedule.csv; CPM impossible"; key["critical_items"] = []; key["milestone_impacts"] = {}
    if mode == "dangling": key["trap_reason"] = "predecessor ids that do not exist and a PO line whose item is not on the schedule"; key["critical_items"] = []; key["milestone_impacts"] = {}
    write_case(SPEC, n, d, "synthetic" if not trap else "trap", inp, key,
               {"generator": "evals/heldout/_build/b24.py", "seed": seed, "sources": [], "names": names_source()},
               "CPM by calendar days, finish-to-start, no lags; need_date = project_start + early start of the activity that sets the item; "
               "item impact = largest milestone EF shift when only that item's delay is applied; milestone_impacts apply all delays together. "
               + ("Trap: " + key.get("trap_reason", "") if trap else f"{len(key['critical_items'])} seeded critical items, {n_absorb} late-but-absorbed, rest on time."), trap=trap)
    return len(acts)

CFG = [  # n, seed, nact, nws, n_crit, n_absorb, updates, mode
    (1, 10241, 95, 4, 3, 2, False, "normal"), (2, 10242, 120, 5, 4, 2, False, "normal"), (3, 10243, 85, 3, 2, 1, False, "normal"),
    (4, 10244, 140, 5, 5, 3, False, "normal"), (5, 10245, 105, 4, 3, 3, True, "normal"), (6, 10246, 130, 5, 2, 2, True, "normal"),
    (7, 10247, 90, 4, 4, 1, False, "normal"), (8, 10248, 110, 4, 3, 0, False, "normal"), (9, 10249, 100, 4, 3, 1, False, "dangling"),
    (10, 10250, 100, 4, 3, 1, False, "cycle")]
if __name__ == "__main__":
    for c in CFG:
        n_absorb = c[5]
        na = build_one(*c); print(c[0], na)
