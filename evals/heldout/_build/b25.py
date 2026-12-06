"""Builder for expediting_tracker held-out cases (seeds 10250+... uses 10251-10260)."""
import sys, json, datetime as dt
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from lib import *
SPEC = "expediting_tracker"
ITEMS = [("Diesel generator set 2000 kW", "diesel-generator-set-2000-kw"), ("Paralleling switchgear 480 V", "paralleling-switchgear-480-v"),
         ("UPS module 800 kVA", "ups-module-800-kva"), ("Pad-mounted transformer 2500 kVA", "pad-mounted-transformer-2500-kva"),
         ("Low-voltage switchboard 4000 A", "low-voltage-switchboard-4000-a"), ("Automatic transfer switch 3000 A", "automatic-transfer-switch-3000-a"),
         ("Busway run 3000 A", "busway-run-3000-a"), ("Battery cabinet string 600 V DC", "battery-cabinet-string-600-v-dc"),
         ("Power distribution unit 500 kVA", "power-distribution-unit-500-kva"), ("Load bank 2000 kW", "load-bank-2000-kw"),
         ("MV switchgear lineup 15 kV", "mv-switchgear-lineup-15-kv"), ("Static transfer switch 800 A", "static-transfer-switch-800-a")]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
def dfmt(r, d, style=None):
    style = style or r.choice(range(6))
    m = MONTHS[d.month - 1]
    return [f"{m} {d.day}, {d.year}", f"{d.day} {m[:3]} {d.year}", d.isoformat(), f"{m[:3]} {d.day}, {d.year}", f"{m} {d.day}{'th' if 11<=d.day<=13 else {1:'st',2:'nd',3:'rd'}.get(d.day%10,'th')}, {d.year}", f"{d.strftime('%a')} {m[:3]} {d.day} {d.year}"][style]
def lref(r, po, ln, desc):
    return r.choice([f"PO {po} line {ln}", f"your order {po}, item {ln} ({desc})", f"{po}-{ln} {desc}", f"PO#{po} ln {ln}", f"{desc} on PO {po} (line {ln})"])

FIRM = ["Update on {ref}: we have re-baselined the ship date. The new confirmed ship date is {d}. Apologies for the change.",
        "Following the shop review, {ref} will now ship on {d}. This is our firm commitment.",
        "Hi, quick note. Production slot for {ref} moved. Please change the promise date to {d}.",
        "Confirming revised delivery for {ref}: {d}. Order acknowledgement revision to follow.",
        "Regarding {ref}: the factory has confirmed {d} as the new ship date.",
        "Per our call, {ref} is now scheduled for {d}. Please update your records."]
PULL = ["Good news, {ref} is ahead of plan; we can now ship on {d}.", "We pulled in {ref}: new confirmed ship date {d}."]
TENT = ["On {ref}: we are working to recover and the target might be around {d}, but this is not confirmed and depends on the sub-supplier.",
        "FYI for {ref}. Best case {d}, no commitment yet; we will confirm once the castings clear inspection.",
        "{ref}: still waiting on the engine vendor. Possibly {d}, please do not rely on this until we confirm."]
COND = ["{ref}: we can hold {d} only if approved drawings are returned by Friday. Otherwise the date will move. We will confirm."]
STAT = {"shipped": ["Shipping notice: {ref} left our dock today. Tracking to follow.", "{ref} has shipped; truck departed this morning."],
        "on hold": ["{ref} is on credit hold pending the revised terms; no production until released.", "We have put {ref} on hold at your request, awaiting the released drawings."],
        }
QTY = ["As discussed, we are splitting {ref}: the order quantity is now {q} units under this line.", "Per your change order, {ref} is amended to a quantity of {q}."]
CHASE = ["Hi, any update on {ref}? Site needs a firm date this week.", "Following up on {ref}, please confirm the current ship date."]
def quoted(prev_body, prev_from, when):
    return "\n\nOn " + when + ", " + prev_from + " wrote:\n" + "\n".join("> " + l for l in prev_body.split("\n"))

def build(n, seed, n_po, days, mode="normal"):
    r = rng(seed)
    d = case_dir(SPEC, n)
    sup = pick(company_pool(), r, n_po); people = pick(people_pool(), r, n_po + 3)
    buyer = people[-1]; buyer_addr = f"{buyer.split()[0].lower()}.{buyer.split()[1].lower()}@buyerco-procurement.example"
    base = dt.date(2027, r.randint(1, 8), r.randint(1, 20)); pos = []; state = {}; items = r.sample(ITEMS, 12)
    pn = r.randint(4500100, 4507000); ii = 0
    for si, s in enumerate(sup):
        pn += r.randint(5, 60); lines = []
        for li in range(r.randint(2, 3)):
            desc, key = items[ii]; ii += 1
            need = base + dt.timedelta(days=r.randint(120, 330)); prom = need - dt.timedelta(days=r.randint(-10, 40))
            ln = str((li + 1) * 10)
            lines.append({"line": ln, "item_key": key, "description": desc, "qty": float(r.randint(1, 4)), "unit_price": float(r.randint(10, 900) * 1000), "promised_date": prom.isoformat(), "need_date": need.isoformat()})
            state[(f"{pn}", ln)] = {"prom": prom, "need": need, "qty": lines[-1]["qty"], "desc": desc, "sup": si}
        pos.append({"po_number": f"{pn}", "vendor": {"name": s, "country": "US"}, "lines": lines})
    contacts = [{"name": people[i], "addr": email_of(people[i], sup[i])} for i in range(n_po)]
    t0 = dt.datetime.combine(base - dt.timedelta(days=days + 3), dt.time(8, 0))
    msgs = []; updates = []; slips = []; mid = [0]; keys = list(state)
    def send(day, hour, frm_i, subj, body, internal=False, force_id=None):
        mid[0] += 1
        addr = buyer_addr if internal else contacts[frm_i]["addr"]
        t = t0 + dt.timedelta(days=day, hours=hour, minutes=r.randint(0, 59))
        m = {"message_id": force_id or f"<{r.randint(10**7,10**8-1):x}.{mid[0]}@{short(sup[frm_i]) if not internal else 'buyerco-procurement'}.example>", "received_at": t.isoformat() + "Z", "from_addr": addr, "subject": subj, "body": body}
        msgs.append(m); return m
    def sig(i): return f"\n\nBest regards,\n{contacts[i]['name']}\nOrder Desk, {sup[i]}"
    events = []
    # build per-line events
    for k in keys:
        st = state[k]; ne = r.choice([0, 1, 1, 2, 2, 3]) if mode == "normal" else r.choice([0, 1])
        days_pick = sorted(r.sample(range(0, days), min(ne, days)))
        for j_, dd in enumerate(days_pick): events.append((dd, k, r.choice(["slip", "slip", "slip", "pull", "qty"] + (["status"] if j_ == len(days_pick) - 1 else []))))
    events.sort(key=lambda e: e[0])
    cur = {k: dict(v) for k, v in state.items()}
    last_msg = {}
    for dd, k, typ in events:
        st = cur[k]; po, ln = k; i = st["sup"]; ref = lref(r, po, ln, st["desc"]); hr = r.randint(7, 17)
        if typ in ("slip", "pull"):
            delta = r.randint(7, 45) if typ == "slip" else -r.randint(5, 14)
            new = st["prom"] + dt.timedelta(days=delta)
            body = r.choice(FIRM if typ == "slip" else PULL).format(ref=ref, d=dfmt(r, new)) + sig(i)
            if r.random() < 0.5 and k in last_msg:
                body += quoted(last_msg[k]["body"], contacts[i]["name"], dfmt(r, dt.date.fromisoformat(last_msg[k]["received_at"][:10]), 3))
            m = send(dd, hr, i, r.choice([f"RE: PO {po} status", f"Revised ship date - PO {po}", f"Schedule update {po}"]), body)
            updates.append({"po_number": po, "line": ln, "field": "promised_date", "old": st["prom"].isoformat(), "new": new.isoformat(), "message_id": m["message_id"]})
            if delta > 0: slips.append({"po_number": po, "line": ln, "slip_days": delta, "flag_on_message_id": m["message_id"], "vs_need_date_days": (new - st["need"]).days})
            st["prom"] = new; last_msg[k] = m
        elif typ == "qty":
            q = max(1, int(st["qty"]) + r.choice([-1, 1])) if st["qty"] > 1 else int(st["qty"]) + 1
            m = send(dd, hr, i, f"Quantity amendment {po}", r.choice(QTY).format(ref=ref, q=q) + sig(i))
            updates.append({"po_number": po, "line": ln, "field": "qty", "old": str(int(st["qty"])), "new": str(q), "message_id": m["message_id"]}); st["qty"] = float(q); last_msg[k] = m
        else:
            s_ = r.choice(list(STAT)); m = send(dd, hr, i, f"{s_.title()}: PO {po}", r.choice(STAT[s_]).format(ref=ref) + sig(i))
            updates.append({"po_number": po, "line": ln, "field": "status", "old": None, "new": s_, "message_id": m["message_id"]}); last_msg[k] = m
    # distractors (do not change anything)
    for _ in range(r.randint(3, 5)):
        k = r.choice(keys); st = cur[k]; po, ln = k; i = st["sup"]
        kind = r.choice(["tent", "chase", "fwd", "cond", "old"])
        fake = st["prom"] + dt.timedelta(days=r.randint(20, 60)); ref = lref(r, po, ln, st["desc"])
        if kind == "tent": body = r.choice(TENT).format(ref=ref, d=dfmt(r, fake)) + sig(i); subj = f"Where we stand on {po}"
        elif kind == "cond": body = r.choice(COND).format(ref=ref, d=dfmt(r, fake)) + sig(i); subj = f"Conditional date {po}"
        elif kind == "chase": body = r.choice(CHASE).format(ref=ref) + f"\n\n{buyer}\nProcurement"; subj = f"Chasing {po}"
        elif kind == "fwd":
            other = f"{r.randint(5300000, 5399999)}"
            body = f"FYI, see below, not sure if this concerns your job.\n\n---------- Forwarded message ----------\nFrom: logistics@{short(sup[i])}-mail.example\nSubject: ship date PO {other}\n\nPO {other} line 10 now ships {dfmt(r, fake)}.\n" + sig(i); subj = f"Fwd: ship date PO {other}"
        else:
            body = f"Thanks for your note. Nothing new on {ref}; the date we gave you on {dfmt(r, st['prom'] - dt.timedelta(days=20))} stands as discussed.\n" + sig(i); subj = f"RE: {po}"
        send(r.randint(0, days - 1), r.randint(7, 17), i, subj, body, internal=(kind == "chase"))
    msgs.sort(key=lambda m: m["received_at"])
    final = {f"{k[0]}|{k[1]}": cur[k]["prom"].isoformat() for k in keys}
    # order updates/slips by message order
    idx = {m["message_id"]: j for j, m in enumerate(msgs)}
    updates.sort(key=lambda u: idx[u["message_id"]]); slips.sort(key=lambda u: idx[u["flag_on_message_id"]])
    trap = mode != "normal"
    if mode == "vague":
        for k in keys[:2]:
            po, ln = k; st = state[k]; i = st["sup"]
        msgs, updates, slips = [], [], []; cur = {k: dict(v) for k, v in state.items()}
        mid[0] = 0
        for jj, k in enumerate(keys[:4]):
            po, ln = k; st = state[k]; i = st["sup"]; ref = lref(r, po, ln, st["desc"]); fake = st["prom"] + dt.timedelta(days=r.randint(15, 60))
            send(jj * 2, 9, i, f"Status {po}", r.choice(TENT).format(ref=ref, d=dfmt(r, fake)) + sig(i))
        send(7, 11, 0, "Order not in your system?", f"We are showing PO 4599{r.randint(100,999)} line 10 for a switchboard, shipping {dfmt(r, base + dt.timedelta(days=200))}. Please confirm this is yours." + sig(0))
        msgs.sort(key=lambda m: m["received_at"]); final = {f"{k[0]}|{k[1]}": state[k]["prom"].isoformat() for k in keys}
    if mode == "conflict":
        msgs, updates, slips = [], [], []; mid[0] = 0
        k = keys[0]; po, ln = k; st = state[k]; i = st["sup"]; ref = lref(r, po, ln, st["desc"])
        a = st["prom"] + dt.timedelta(days=21); b = st["prom"] + dt.timedelta(days=63)
        send(2, 9, i, f"Revised ship date {po}", r.choice(FIRM).format(ref=ref, d=dfmt(r, a)) + sig(i))
        # second sender, same supplier, same day window, contradictory firm date
        m2 = send(2, 15, i, f"Delivery schedule {po}", r.choice(FIRM).format(ref=ref, d=dfmt(r, b)) + f"\n\nRegards,\nLogistics Planning, {sup[i]}")
        m2["from_addr"] = f"logistics@{short(sup[i])}-mail.example"
        for jj, kk in enumerate(keys[1:3]):
            send(4 + jj, 10, state[kk]["sup"], f"RE: {kk[0]}", r.choice(CHASE).format(ref=lref(r, kk[0], kk[1], state[kk]["desc"])) + f"\n\n{buyer}", internal=True)
        msgs.sort(key=lambda m: m["received_at"]); final = {f"{kk[0]}|{kk[1]}": state[kk]["prom"].isoformat() for kk in keys}
    restart = r.randint(max(1, len(msgs) // 3), max(2, 2 * len(msgs) // 3))
    key = {"final_promised": final, "slips": slips, "restart_after_message": restart, "n_messages": len(msgs),
           "updates": updates, "final_qty": {f"{k[0]}|{k[1]}": cur[k]["qty"] for k in keys} if mode == "normal" else {},
           "lines_after_need_date": [f"{k[0]}|{k[1]}" for k in keys if cur[k]["prom"] > state[k]["need"] and mode == "normal"],
           "idempotent_refeed": "feeding the same message_ids again must leave final_promised and state_version unchanged"}
    if trap: key["trap_reason"] = {"vague": "only tentative or unconfirmed dates plus a PO that is not in the list", "conflict": "two contradictory firm dates for one line from two senders on the same day"}[mode]
    inp = {"state_id": f"ho_et_{n:03d}_{seed}", "pos": pos, "messages": msgs}
    write_case(SPEC, n, d, "trap" if trap else "synthetic", inp, key, {"generator": "evals/heldout/_build/b25.py", "seed": seed, "sources": [], "names": names_source()},
               f"{days}-day thread, {len(msgs)} messages with quoted replies, forwards, tentative/conditional dates (not updates). slip = firm promised date moved later; flagged on the message that states it. "
               + ("Trap: " + key["trap_reason"] if trap else ""), trap=trap)
    return len(msgs)
CFG = [(1, 10251, 2, 10, "normal"), (2, 10252, 3, 10, "normal"), (3, 10253, 2, 10, "normal"), (4, 10254, 3, 10, "normal"), (5, 10255, 3, 10, "normal"),
       (6, 10256, 2, 10, "normal"), (7, 10257, 3, 10, "normal"), (8, 10258, 3, 10, "normal"), (9, 10259, 3, 10, "vague"), (10, 10260, 3, 10, "conflict")]
if __name__ == "__main__":
    for c in CFG: print(c[0], build(*c))
