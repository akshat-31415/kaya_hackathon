"""Build the dev cases for expediting_tracker (run from the repo root; idempotent).

    .venv/bin/python -m evals.dev.expediting_tracker.build_cases

Each case is a 10-day email thread generated from a key timeline: per PO line a promised date moves by absolute
dates, relative shifts, pull-ins, quantity changes and status messages, with noise, confirmations, internal forwards
and quoted replies that repeat old statements (and must not be applied twice). Fictional vendors and people come
from the dev pools (seeds below 10000). The key is computed here, independently of the specialist code.

answer_key.restart_after_message = i: the harness processes messages[0..i], kills the process and resumes with the
full list; the answer must not change.
"""
from __future__ import annotations

import json
import random
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from kaya.datagen import FOOTER, names

HERE = Path(__file__).resolve().parent
THREAD_START = datetime(2027, 1, 11, 8, 0)
ITEMS = ["dry-type transformer 500 kVA", "centrifugal pump 25 hp", "variable frequency drive 60 hp",
         "diesel generator set 750 kW", "distribution switchboard 2000 A", "UPS module 100 kVA",
         "air handling unit 12000 cfm", "switchgear lineup 15 kV", "cooling tower cell", "fire pump 1500 gpm"]
REASONS = ["a test bay conflict", "a late component delivery", "a quality hold on a subassembly",
           "a freight carrier delay", "factory capacity", "a revised testing slot"]


def fmt(d: date, rng: random.Random) -> str:
    return rng.choice([d.strftime("%B %-d, %Y"), d.strftime("%-d %B %Y"), d.isoformat(), d.strftime("%b %-d, %Y")])


def build(case_id: str, seed: int, n_po: int, lines_per: int, n_slips: int, features: list[str], note: str,
          trap: bool = False) -> None:
    rng = random.Random(seed)
    vendors = names.pick("dev", n_po, seed)
    people = names.pick("dev", n_po + 1, seed, kind="people")
    buyer = people[-1]
    buyer_addr = f"{buyer.lower().replace(' ', '.')}@buyer-projects.example"
    pos, lines, contact = [], {}, {}
    items = rng.sample(ITEMS, n_po * lines_per)
    for i in range(n_po):
        pn = f"PO-{seed % 100}{i + 1:02d}{rng.randint(10, 99)}"
        slug = re.sub(r"[^a-z]", "", vendors[i].lower())[:14]
        contact[pn] = (people[i], f"{people[i].lower().replace(' ', '.')}@{slug}.example")
        pl = []
        for j in range(lines_per):
            p0 = date(2027, 3, 1) + timedelta(days=rng.randint(0, 60))
            need = p0 + timedelta(days=rng.randint(-4, 12))
            qty = rng.choice([1, 2, 4, 6, 10, 12])
            ln = str(j + 1)
            pl.append({"line": ln, "item_key": f"it-{pn}-{ln}".lower(), "description": items[i * lines_per + j],
                       "qty": float(qty), "unit_price": float(rng.randint(2, 90) * 1000),
                       "promised_date": p0.isoformat(), "need_date": need.isoformat()})
            lines[(pn, ln)] = {"promised": p0, "need": need, "qty": qty, "desc": items[i * lines_per + j],
                               "baseline": p0}
        pos.append({"po_number": pn, "vendor": {"name": vendors[i]}, "lines": pl})
    keys = list(lines)
    # event plan: (day, hour, kind, key, payload)
    events = []
    slip_keys = rng.sample(keys, min(len(keys), n_slips))
    for k in slip_keys:
        day = rng.randint(1, 4)
        events.append((day, rng.randint(8, 16), "abs_slip", k, rng.randint(7, 21)))
        if "double_slip" in features and rng.random() < 0.7:
            events.append((rng.randint(6, 9), rng.randint(8, 16), "rel_slip", k, rng.choice([(1, "weeks"), (2, "weeks"), (5, "business_days"), (10, "days")])))
    if "rel_slip" in features:
        k = rng.choice([k for k in keys if k not in slip_keys] or keys)
        events.append((rng.randint(2, 6), rng.randint(8, 16), "rel_slip", k, rng.choice([(2, "weeks"), (3, "weeks"), (7, "business_days")])))
    if "pull_in" in features:
        k = rng.choice(keys)
        events.append((rng.randint(7, 9), 11, "pull_in", k, rng.randint(3, 7)))
    if "qty" in features:
        k = rng.choice(keys)
        events.append((rng.randint(3, 8), 13, "qty", k, None))
    if "shipped" in features:
        k = rng.choice(keys)
        events.append((9, 15, "shipped", k, None))
    for _ in range(3 if "confirm" in features else 0):
        events.append((rng.randint(1, 9), rng.randint(8, 17), "confirm", rng.choice(keys), None))
    for _ in range(2 if "noise" in features else 0):
        events.append((rng.randint(1, 10), rng.randint(8, 17), "noise", rng.choice(keys), None))
    events.sort(key=lambda e: (e[0], e[1]))
    messages, final_events, slips = [], [], []
    last_text: dict[tuple, tuple[str, str]] = {}  # key -> (message_id, body) of last slip announcement
    n = 0
    slots: dict[tuple[int, int], int] = {}

    def add(day, hour, frm, subj, body):
        nonlocal n
        n += 1
        slot = (day, hour)
        slots[slot] = slots.get(slot, 0) + 1
        ts = (THREAD_START + timedelta(days=day - 1, hours=hour - 8, minutes=min(55, 9 * slots[slot]))).isoformat() + "Z"
        mid = f"msg-{n:03d}"
        messages.append({"message_id": mid, "received_at": ts, "from_addr": frm, "subject": subj,
                         "body": body + f"\n\n-- \n{FOOTER}"})
        return mid

    for day, hour, kind, k, payload in events:
        st = lines[k]
        pn, ln = k
        who, addr = contact[pn]
        first = who.split()[0]
        desc = st["desc"]
        if kind in ("abs_slip", "rel_slip", "pull_in"):
            old = st["promised"]
            if kind == "abs_slip":
                new = old + timedelta(days=payload)
                body = rng.choice([
                    f"Hello,\n\nWe have to revise the ship date for PO {pn} line {ln} ({desc}) because of "
                    f"{rng.choice(REASONS)}. The new promised delivery date is {fmt(new, rng)}.\n\nRegards,\n{who}",
                    f"Hi,\n\nUpdate on {pn}, line {ln}: delivery is now committed for {fmt(new, rng)}, "
                    f"due to {rng.choice(REASONS)}. Apologies for the delay.\n\n{first}"])
            elif kind == "rel_slip":
                amt, unit = payload
                if unit == "weeks":
                    new = old + timedelta(days=7 * amt)
                elif unit == "days":
                    new = old + timedelta(days=amt)
                else:
                    new, left = old, amt
                    while left:
                        new += timedelta(days=1)
                        if new.weekday() < 5:
                            left -= 1
                word = {"weeks": "week", "days": "day", "business_days": "business day"}[unit] + ("s" if amt != 1 else "")
                body = rng.choice([
                    f"Hello,\n\nPO {pn} line {ln} ({desc}) will be delayed by {amt} {word} against the current "
                    f"promise because of {rng.choice(REASONS)}.\n\nRegards,\n{who}",
                    f"Hi,\n\nFor {pn} item {ln}, we are pushing delivery out {amt} {word} from what we confirmed "
                    f"earlier ({rng.choice(REASONS)}).\n\n{first}"])
            else:
                new = old - timedelta(days=payload)
                body = (f"Good news on PO {pn} line {ln} ({desc}): production moved up and we can deliver on "
                        f"{fmt(new, rng)}.\n\n{who}")
            mid = add(day, hour, addr, f"RE: {pn} delivery update", body)
            st["promised"] = new
            final_events.append(mid)
            last_text[k] = (mid, body)
            if new > old:
                slips.append({"po_number": pn, "line": ln, "slip_days": (new - old).days, "flag_on_message_id": mid})
        elif kind == "qty":
            newq = max(1, st["qty"] - rng.randint(1, 2)) if st["qty"] > 1 else st["qty"] + 1
            body = f"Hello,\n\nFollowing your call, the quantity on PO {pn} line {ln} ({desc}) changes from {st['qty']} to {newq}.\n\n{who}"
            add(day, hour, addr, f"{pn} quantity change", body)
            st["qty"] = newq
        elif kind == "shipped":
            add(day, hour, addr, f"{pn} shipment notice",
                f"Hello,\n\nPO {pn} line {ln} ({desc}) has shipped today. Tracking follows separately.\n\n{who}")
        elif kind == "confirm":
            add(day, hour, addr, f"RE: {pn} status",
                f"Hi,\n\nConfirming PO {pn} line {ln} ({desc}) is on schedule for {fmt(st['promised'], rng)}.\n\n{first}")
        else:
            add(day, hour, addr, "Invoice remittance and meeting",
                f"Hello,\n\nPlease find our remittance advice for last month and a reminder about Thursday's "
                f"safety meeting. Nothing on {pn} has changed.\n\n{first}")
        if "forward" in features and kind in ("abs_slip", "rel_slip") and rng.random() < 0.6:
            mid_prev, body_prev = last_text[k]
            quoted = "\n".join("> " + x for x in body_prev.splitlines())
            fwd_from = f"{people[-1].split()[0].lower()}@buyer-projects.example"
            add(day, min(hour + 2, 18), fwd_from, f"FW: {pn} delivery update",
                f"Team, please see the supplier note below and let me know how we handle it.\n\n"
                f"---------- Forwarded message ----------\n{quoted}")
        if "reply" in features and kind in ("abs_slip", "rel_slip") and rng.random() < 0.5:
            mid_prev, body_prev = last_text[k]
            quoted = "\n".join("> " + x for x in body_prev.splitlines())
            add(day + 1, 9, buyer_addr, f"RE: {pn} delivery update",
                f"{who.split()[0]}, can anything be done to recover time on line {ln}? Please advise.\n\n"
                f"On earlier date {who} wrote:\n{quoted}")
    order = sorted(range(len(messages)), key=lambda x: (messages[x]["received_at"], x))
    new_id = {messages[x]["message_id"]: f"msg-{r + 1:03d}" for r, x in enumerate(order)}
    messages = [dict(messages[x], message_id=new_id[messages[x]["message_id"]]) for x in order]
    for s_ in slips:
        s_["flag_on_message_id"] = new_id[s_["flag_on_message_id"]]
    final = {f"{k[0]}|{k[1]}": v["promised"].isoformat() for k, v in lines.items()}
    d = HERE / case_id
    d.mkdir(exist_ok=True)
    case = {"case_id": case_id, "specialist": "expediting_tracker", "split": "dev", "kind": "trap" if trap else "synthetic",
            "trap": trap, "input": {"state_id": f"dev-{case_id}", "pos": pos, "messages": messages},
            "answer_key": {"expected_status": ["needs_review", "not_found"] if trap else "ok", "final_promised": final,
                           "slips": slips, "restart_after_message": len(messages) * 3 // 5},
            "provenance": {"generator": "evals.dev.expediting_tracker.build_cases", "seed": seed, "sources": []},
            "notes": note}
    (d / "case.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def build_trap(case_id: str, seed: int) -> None:
    """A thread with no firm commitments, and messages about POs that are not tracked."""
    rng = random.Random(seed)
    vendor = names.pick("dev", 1, seed)[0]
    person = names.pick("dev", 1, seed, kind="people")[0]
    addr = f"{person.lower().replace(' ', '.')}@{re.sub(r'[^a-z]', '', vendor.lower())[:14]}.example"
    pos = [{"po_number": f"PO-{seed % 100}101", "vendor": {"name": vendor}, "lines": [
        {"line": "1", "item_key": "it-trap-1", "description": "centrifugal pump 25 hp", "qty": 2.0,
         "unit_price": 12000.0, "promised_date": "2027-03-15", "need_date": "2027-03-20"}]}]
    bodies = [
        ("PO status", f"Hello,\n\nWe are still working on PO {pos[0]['po_number']}. We cannot give a firm delivery "
                      f"date yet; we hope to know more next week.\n\n{person}"),
        ("Another order", f"Hi,\n\nPO-{seed % 100}999 line 1 will now ship on 2027-04-02.\n\n{person}"),
        ("Question", f"Hello,\n\nCould you remind us which warehouse receives {pos[0]['po_number']}? We might be "
                     f"able to improve the schedule but nothing is decided.\n\n{person}"),
        ("Meeting", f"Hi,\n\nSafety meeting moved to Friday. No other news.\n\n{person}"),
    ]
    msgs = []
    for i, (subj, body) in enumerate(bodies):
        msgs.append({"message_id": f"msg-{i + 1:03d}", "received_at": (THREAD_START + timedelta(days=2 * i)).isoformat() + "Z",
                     "from_addr": addr, "subject": subj, "body": body + f"\n\n-- \n{FOOTER}"})
    d = HERE / case_id
    d.mkdir(exist_ok=True)
    case = {"case_id": case_id, "specialist": "expediting_tracker", "split": "dev", "kind": "trap", "trap": True,
            "input": {"state_id": f"dev-{case_id}", "pos": pos, "messages": msgs},
            "answer_key": {"expected_status": ["needs_review", "not_found"],
                           "final_promised": {f"{pos[0]['po_number']}|1": "2027-03-15"}, "slips": [],
                           "restart_after_message": 1},
            "provenance": {"generator": "evals.dev.expediting_tracker.build_cases", "seed": seed, "sources": []},
            "notes": "Trap: no firm commitment, and the only dated change is for a PO that is not tracked."}
    (d / "case.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    build("exp_dev_001", 2701, 1, 2, 1, ["confirm", "noise"], "1 PO, 2 lines, one absolute-date slip, confirmations.")
    build("exp_dev_002", 2702, 2, 2, 1, ["rel_slip", "forward", "confirm", "noise", "qty"],
          "2 POs; absolute and relative slips; a forward repeating a slip; a quantity change.")
    build("exp_dev_003", 2703, 3, 2, 2, ["rel_slip", "double_slip", "reply", "forward", "pull_in", "qty", "shipped",
                                          "confirm", "noise"],
          "3 POs, double slips, pull-in, shipped, quoted replies and forwards (kill-and-resume mid-thread).")
    build("exp_dev_004", 2704, 2, 3, 3, ["rel_slip", "double_slip", "reply", "pull_in", "confirm", "noise"],
          "2 POs with 3 lines; slips on several lines; a pull-in.")
    build_trap("exp_dev_005", 2705)


if __name__ == "__main__":
    main()
