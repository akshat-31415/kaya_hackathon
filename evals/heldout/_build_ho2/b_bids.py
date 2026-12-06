"""Builders for #16 bid_exclusions_extractor, #17 bid_math_checker, #18 commercial_terms_reviewer."""
import csv
import json
import random
import statistics
import sys
from collections import defaultdict
from datetime import date, timedelta

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import *

# ================================================================== #16
EXCL_SLOTS = ["offloading and rigging at site", "seismic anchorage design and calculations", "temporary power during commissioning",
              "concrete housekeeping pads", "cable terminations and lugs", "travel for factory witness testing",
              "site storage beyond 30 days", "sales tax and import duties", "field wiring and conduit", "arc-flash labels and studies",
              "spare parts and special tools", "export crating", "crane and lifting equipment", "painting of touch-up damage after delivery",
              "protective relay settings and coordination study", "removal of packing and debris"]
EXCL_T = ["Our price excludes {x}.", "The quoted price does not include {x}.", "{X} by others.", "No allowance has been made for {x}.",
          "Pricing is exclusive of {x}.", "We have not priced {x}."]
COND_SLOTS = [("payment of {p} percent of the order value on acceptance is a condition of this offer", "payment of {p} percent of the order value"),
              ("this offer is conditional on award of the complete package", "conditional on award of the complete package"),
              ("delivery dates are conditional on return of approved drawings within {d} days", "approved drawings within {d} days"),
              ("this offer is conditional on the buyer providing a firm delivery site by {m}", "firm delivery site"),
              ("our prices are conditional on acceptance of our standard warranty terms", "standard warranty terms")]
ASSUME = [("We have assumed that site access allows a {t}-ton crane", "assumed that site access allows a {t}-ton crane"),
          ("We have assumed a single mobilisation and a single delivery", "single mobilisation and a single delivery"),
          ("The price assumes a 480 V, 3-phase, 60 Hz supply at the point of connection", "assumes a 480 V, 3-phase, 60 Hz supply"),
          ("We assume the buyer's electrician will make all final connections", "buyer's electrician will make all final connections"),
          ("The offer assumes that factory acceptance testing is witnessed on a single day", "factory acceptance testing is witnessed on a single day")]
CLAR = [("Our interpretation of the specification is that bypass switching is required for the main units only", "bypass switching is required for the main units only"),
        ("Where the specification gives a range, we have priced the middle value", "we have priced the middle value"),
        ("We understand that the drawings take precedence over the narrative where the two differ", "drawings take precedence over the narrative"),
        ("We have read the specification as requiring one set of operation and maintenance manuals", "one set of operation and maintenance manuals"),
        ("We confirm that the enclosure rating priced is the one stated on the equipment schedule", "enclosure rating priced is the one stated on the equipment schedule")]
ALT = [("Alternate A: an extended {y}-year parts warranty is available for an additional ${a}", "extended {y}-year parts warranty"),
       ("Alternate B: deduct ${a} if the buyer collects the equipment from our works", "deduct ${a} if the buyer collects"),
       ("Alternate C: remote monitoring package, add ${a}", "remote monitoring package, add ${a}"),
       ("Alternate D: stainless steel enclosure in place of painted steel, add ${a}", "stainless steel enclosure in place of painted steel")]
VALID = [("This offer remains valid for {v} days from the bid date", "valid for {v} days"),
         ("Prices are held until {dt} and are subject to review after that date", "held until {dt}"),
         ("The quotation expires {v} days after the closing date", "expires {v} days after the closing date")]


def mk_items(rng: random.Random, spec_mix: dict[str, int]):
    """Return list of (type, sentence, text_contains)."""
    out = []
    slots = rng.sample(EXCL_SLOTS, spec_mix.get("exclusion", 0))
    for x in slots:
        t = rng.choice(EXCL_T)
        sent = t.format(x=x, X=x[0].upper() + x[1:])
        out.append(("exclusion", sent, x))
    for t, k in rng.sample(COND_SLOTS, spec_mix.get("condition", 0)):
        vals = dict(p=rng.choice([20, 30, 40, 50]), d=rng.choice([7, 10, 14]), m=rng.choice(["1 March", "15 April", "1 June"]))
        out.append(("condition", (t.format(**vals)[0].upper() + t.format(**vals)[1:]) + ".", k.format(**vals)))
    for t, k in rng.sample(ASSUME, spec_mix.get("assumption", 0)):
        vals = dict(t=rng.choice([40, 60, 90]))
        out.append(("assumption", t.format(**vals) + ".", k.format(**vals)))
    for t, k in rng.sample(CLAR, spec_mix.get("clarification", 0)):
        out.append(("clarification", t + ".", k))
    for t, k in rng.sample(ALT, spec_mix.get("alternate", 0)):
        vals = dict(y=rng.choice([3, 5]), a=f"{rng.randrange(8, 90) * 250:,}")
        out.append(("alternate", t.format(**vals) + ".", k.format(**vals)))
    for t, k in rng.sample(VALID, spec_mix.get("validity", 0)):
        vals = dict(v=rng.choice([30, 45, 60, 90]), dt=rng.choice(["30 April 2027", "15 May 2027", "1 June 2027"]))
        out.append(("validity", t.format(**vals) + ".", k.format(**vals)))
    rng.shuffle(out)
    return out


CLEAN_SENT = ["Our price includes supply, factory testing, and delivery to the named site.",
              "The equipment is built to the standards listed in the specification.",
              "Our works has been manufacturing this class of equipment for many years.",
              "All drawings will be issued for approval within the period in the schedule.",
              "A named project manager will be your single point of contact."]


def bid_blocks(co, pkg, ref, price, items, rng, layout):
    """Return reportlab blocks for a bid letter; layout 'prose' hides items in paragraphs, 'list' puts them in a section."""
    intro = [("h1", f"{co}"), ("p", f"Proposal for {pkg}"), ("kv", [("Reference", ref), ("Bid price", f"${price:,.2f}"), ("Currency", "USD")]),
             ("p", f"{co} is pleased to submit this proposal for the {pkg}. " + rng.choice(CLEAN_SENT) + " " + rng.choice(CLEAN_SENT))]
    sents = [s for _, s, _ in items]
    if layout == "prose":
        n = len(sents)
        cut = [0, n // 3, 2 * n // 3, n]
        paras = []
        for a, b in zip(cut, cut[1:]):
            paras.append(("p", " ".join([rng.choice(CLEAN_SENT)] + sents[a:b] + [rng.choice(CLEAN_SENT)])))
        return intro + [("h2", "Commercial notes")] + paras + [("p", "We thank you for the opportunity to bid.")]
    return intro + [("h2", "Scope"), ("p", rng.choice(CLEAN_SENT) + " " + rng.choice(CLEAN_SENT)),
                    ("h2", "Qualifications and notes")] + [("numbered", sents)] + [("p", "We thank you for the opportunity to bid.")]


def build_bex():
    spec = "bid_exclusions_extractor"
    pk = ["main switchgear package", "standby generator package", "UPS and battery package", "pad-mounted transformer package"]
    mixes = [{"exclusion": 4, "condition": 1, "assumption": 1, "validity": 1, "alternate": 1},
             {"exclusion": 3, "condition": 2, "clarification": 2, "alternate": 1, "validity": 1},
             {"exclusion": 2, "condition": 1, "assumption": 2, "clarification": 1, "alternate": 2, "validity": 1},
             {"exclusion": 3, "condition": 1, "assumption": 1, "clarification": 1, "validity": 1}]
    for i in range(4):
        n = i + 1
        seed = 30070 + n
        rng = random.Random(seed)
        co = pick_names(seed, 1)[0]
        price = round(rng.uniform(180, 950) * 1000, 2)
        items = mk_items(rng, mixes[i])
        ref = f"RFQ-{rng.randrange(100, 999)}-{rng.randrange(10, 99)}"
        blocks = bid_blocks(co, pk[i], ref, price, items, rng, "prose" if i in (0, 3) else "list")
        key_items = [{"type": t, "text_contains": k} for t, _, k in items]
        facts = [{"doc": None, "text": k} for _, _, k in items] + [{"doc": None, "text": co}]
        files, docname, sidecar = {}, None, None
        if i == 0:  # PDF letter, serif, prose
            docname = "bid_letter.pdf"
            files["docs/" + docname] = pdf_bytes(blocks, style="serif")
        elif i == 1:  # email-style JSON
            docname = "bid_email.json"
            body = f"Dear buyer,\n\nPlease find our offer for the {pk[i]} (ref {ref}), price ${price:,.2f}.\n\n" + \
                   "\n".join(f"- {s}" for _, s, _ in items) + f"\n\nRegards,\nSales desk, {co}"
            files["docs/" + docname] = email_json(f"sales@{co.split()[0].lower()}.example", "procurement@buyer.example",
                                                  f"Offer {ref}: {pk[i]}", body, "2027-02-10")
        elif i == 2:  # XLSX with a price sheet and a notes sheet
            docname = "bid_form.xlsx"
            files["docs/" + docname] = xlsx_bytes({
                "Price": [["Item", "Description", "Price (USD)"], [1, f"{pk[i]}, supply and delivery", price], ["", "Bidder", co]],
                "Notes": [["No.", "Note"]] + [[j + 1, s] for j, (_, s, _) in enumerate(items)]},
                widths={"Price": [8, 44, 16], "Notes": [6, 110]})
        else:  # PNG scan of a one-page proposal
            docname = "proposal_scan.png"
            pdf = pdf_bytes(blocks, style="sans")
            files["docs/" + docname] = pdf_to_png(pdf, 0, 2.2, rotate_deg=0.4, noise=True, seed=seed)
            files["_render_text/" + docname + ".txt"] = pdf_text(pdf)
        for f in facts:
            f["doc"] = "docs/" + docname
        write_case(spec, n, "synthetic", {"bid_doc": {"path": "docs/" + docname, "title": f"Bid from {co}"}},
                   {"expected_status": "ok", "bidder": co, "items": key_items},
                   {"generator": "evals/heldout/_build_ho2/b_bids.py", "seed": seed, "sources": [], "seeded_facts": facts,
                    "doc_format": docname.rsplit(".", 1)[1]},
                   "Seeded qualifications of 6-9 statements across types, some hidden in running prose among clean sentences.",
                   files=files)
    # trap: not a bid: a buyer's RFQ cover sheet
    co = pick_names(30080, 1)[0]
    blocks = [("h1", "Request for Quotation"), ("kv", [("Issued by", co + " (buyer)"), ("Package", "Low-voltage panelboards"),
              ("Quotation due", "2027-03-02"), ("Questions to", "procurement desk")]),
              ("p", "Suppliers are invited to quote the items on the attached schedule. Quotations must state price, lead time and validity. This notice contains no supplier offer.")]
    write_case(spec, 5, "trap", {"bid_doc": {"path": "docs/rfq_cover.pdf", "title": "RFQ cover sheet"}},
               {"expected_status": trap_status(), "bidder": None, "items": []},
               {"generator": "evals/heldout/_build_ho2/b_bids.py", "seed": 30080, "sources": [],
                "seeded_facts": seeded("docs/rfq_cover.pdf", "Request for Quotation")},
               "Trap: the document is the buyer's request for quotation, not a bid; there are no bidder exclusions to extract.",
               files={"docs/rfq_cover.pdf": pdf_bytes(blocks, style="mono")})


# ================================================================== #17
BT = DATA / "processed" / "bidtabs"


def read_tab(fn):
    return list(csv.DictReader(open(BT / fn, encoding="utf-8")))


def numtxt(v):
    return str(int(v)) if float(v) == int(v) else str(v)


def fnum(x):
    return float(x)


def usable_lines(rows, bidders, min_ext=300.0):
    by = defaultdict(dict)
    for r in rows:
        if r["bidder"] in bidders:
            by[(r["line_no"], r["item_code"], r["description"])][r["bidder"]] = r
    out = []
    for key, d in by.items():
        if len(d) != len(bidders):
            continue
        q = fnum(next(iter(d.values()))["qty"])
        units = {v["unit"] for v in d.values()}
        if len(units) != 1 or list(units)[0] in ("LS", "L.S.") or q <= 1:
            continue
        ps = {b: fnum(v["unit_price"]) for b, v in d.items()}
        if any(p <= 0 for p in ps.values()):
            continue
        ok = True
        for b, p in ps.items():
            others = [x for bb, x in ps.items() if bb != b]
            m = statistics.median(others)
            if not (0.62 <= p / m <= 1.6):
                ok = False
        if not ok:
            continue
        if any(abs(fnum(v["qty"]) * fnum(v["unit_price"]) - fnum(v["extended"])) > 0.011 for v in d.values()):
            continue
        if any(fnum(v["extended"]) < min_ext for v in d.values()):
            continue
        if len(key[2]) > 90:
            continue
        out.append((key, d))
    return sorted(out, key=lambda t: t[0][0])


def top_bidders(totals_fn, n):
    t = list(csv.DictReader(open(BT / totals_fn, encoding="utf-8")))
    t.sort(key=lambda r: float(r["total"]))
    seen, out = set(), []
    for r in t:
        if r["bidder"] not in seen and "ESTIMATE" not in r["bidder"].upper():
            seen.add(r["bidder"])
            out.append(r["bidder"])
    return out[:n]


def mk_lines(sel):
    """sel: list of (key, {bidder: row}) -> list of dict BidLine."""
    lines = []
    for (line_no, code, desc), d in sel:
        for b, r in d.items():
            lines.append({"bidder": b, "line_no": line_no, "description": desc[:90], "qty": fnum(r["qty"]), "unit": r["unit"],
                          "unit_price": round(fnum(r["unit_price"]), 5), "extended": round(fnum(r["extended"]), 2)})
    return lines


def check_math(lines, totals=None):
    """Reference checker (design check only): returns set of (bidder, line_no, kind)."""
    errs = set()
    by = defaultdict(dict)
    for l in lines:
        by[l["line_no"]][l["bidder"]] = l
        if l["unit_price"] is not None and l["extended"] is not None and abs(l["qty"] * l["unit_price"] - l["extended"]) > 0.011:
            errs.add((l["bidder"], l["line_no"], "extension"))
    for ln, d in by.items():
        for b, l in d.items():
            others = [x for bb, x in d.items() if bb != b]
            if len(others) >= 2 and l["unit_price"]:
                m = statistics.median([o["unit_price"] for o in others])
                if l["unit_price"] > 2 * m or l["unit_price"] < 0.5 * m:
                    errs.add((b, ln, "outlier"))
            us = [o["unit"] for o in others]
            if us and all(u == us[0] for u in us) and l["unit"] != us[0]:
                errs.add((b, ln, "unit_mismatch"))
    if totals:
        for b, t in totals.items():
            s = round(sum(l["extended"] for l in lines if l["bidder"] == b), 2)
            if abs(s - t) > 0.011:
                errs.add((b, None, "sum"))
    return errs


def key_from(errs):
    return [{"bidder": b, "line_no": ln, "kind": k} for (b, ln, k) in sorted(errs, key=lambda e: (e[0], str(e[1]), e[2]))]


def bid_tables(lines, bidders):
    by = {b: [l for l in lines if l["bidder"] == b] for b in bidders}
    return by


def build_bmc():
    spec = "bid_math_checker"
    src_ct, src_tn = "data/raw/bidtabs/ctdot_0320-0017.pdf", "data/raw/bidtabs/tdot_20260814_SummaryOfBids.pdf"
    ct = read_tab("ctdot_0320-0017.csv")
    ct_b = top_bidders("ctdot_0320-0017_totals.csv", 4)
    ct_lines = usable_lines(ct, ct_b)
    tn = read_tab("tdot_20260814_SummaryOfBids__CN262056.csv")
    tn_b = top_bidders("tdot_20260814_SummaryOfBids__CN262056_totals.csv", 4)
    tn_lines = usable_lines(tn, tn_b)
    tn2 = read_tab("tdot_20260814_SummaryOfBids__CN262059.csv")
    tn2_b = top_bidders("tdot_20260814_SummaryOfBids__CN262059_totals.csv", 4)
    tn2_lines = usable_lines(tn2, tn2_b)
    print("usable", len(ct_lines), len(tn_lines), len(tn2_lines))
    rng = random.Random(30091)

    def take(pool, n, r):
        idx = sorted(r.sample(range(len(pool)), min(n, len(pool))))
        return [pool[i] for i in idx], [p for j, p in enumerate(pool) if j not in idx]

    # --- case 1: clean real lines
    sel, ct_rest = take(ct_lines, 14, rng)
    lines = mk_lines(sel)
    assert not check_math(lines)
    write_case(spec, 1, "real", {"lines": lines},
               {"expected_status": "ok", "errors": []},
               {"generator": "evals/heldout/_build_ho2/b_bids.py", "seed": 30091, "sources": [src_ct], "seeded_facts": []},
               "Real CT DOT bid-tab lines (4 bidders x 14 lines) with no errors; the reference check of extensions and outliers finds none. Tests false positives.")

    # --- case 2: XLSX per bidder, CT, ext + outlier + sum
    sel, ct_rest = take(ct_rest, 15, random.Random(30092))
    lines = mk_lines(sel)
    ln = [s[0][0] for s in sel]
    b = ct_b
    def find(bidder, line_no):
        return next(l for l in lines if l["bidder"] == bidder and l["line_no"] == line_no)
    l1 = find(b[0], ln[3]); l1["extended"] = round(l1["extended"] + 1000.0, 2)
    l2 = find(b[1], ln[8]); l2["unit_price"] = round(l2["unit_price"] * 3.2, 5); l2["extended"] = round(l2["qty"] * l2["unit_price"], 2)
    totals = {bb: round(sum(l["extended"] for l in lines if l["bidder"] == bb), 2) for bb in b}
    totals[b[2]] = round(totals[b[2]] + 5000.0, 2)
    errs = check_math(lines, totals)
    assert errs == {(b[0], ln[3], "extension"), (b[1], ln[8], "outlier"), (b[2], None, "sum")}, errs
    files, docs, facts = {}, [], []
    for i, bb in enumerate(b):
        rows = [["Line", "Item description", "Quantity", "Unit", "Unit price", "Extended amount"]]
        for l in [x for x in lines if x["bidder"] == bb]:
            rows.append([l["line_no"], l["description"], l["qty"], l["unit"], l["unit_price"], l["extended"]])
        rows.append(["", "", "", "", "TOTAL BID", totals[bb]])
        nm = f"bid_{i + 1}.xlsx"
        files["docs/" + nm] = xlsx_bytes({"Bid schedule": [["Bidder", bb]] + [[]] + rows}, widths={"Bid schedule": [10, 60, 12, 8, 14, 16]}, bold_header=False)
        docs.append({"path": "docs/" + nm, "title": bb})
        facts.append({"doc": "docs/" + nm, "text": bb})
    for bb, ll, nm_i in ((b[0], l1, 0), (b[1], l2, 1)):
        facts.append({"doc": f"docs/bid_{nm_i + 1}.xlsx", "text": numtxt(ll["extended"])})
    facts.append({"doc": "docs/bid_3.xlsx", "text": numtxt(totals[b[2]])})
    write_case(spec, 2, "seeded", {"bids": docs}, {"expected_status": "ok", "errors": key_from(errs)},
               {"generator": "evals/heldout/_build_ho2/b_bids.py", "seed": 30092, "sources": [src_ct],
                "seeded_facts": facts, "seeded_errors": "1 extension (+1000.00), 1 outlier (unit price x3.2, extension consistent), 1 total off by +5000.00"},
               "Real CT DOT lines re-rendered as one XLSX per bidder, with 3 seeded errors.", files=files)

    # --- case 3: PDF per bidder, TN, two extension errors and a sum error
    sel, tn_rest = take(tn_lines, 12, random.Random(30093))
    lines = mk_lines(sel)
    ln = [s[0][0] for s in sel]
    b = tn_b
    l1 = find(b[0], ln[2]); old1 = l1["extended"]; l1["extended"] = round(l1["extended"] * 10, 2) if False else round(l1["extended"] + 2400.0, 2)
    l2 = find(b[1], ln[7]); l2["extended"] = round(l2["extended"] - 735.5, 2)
    totals = {bb: round(sum(l["extended"] for l in lines if l["bidder"] == bb), 2) for bb in b}
    totals[b[3]] = round(totals[b[3]] - 1800.0, 2)
    errs = check_math(lines, totals)
    assert errs == {(b[0], ln[2], "extension"), (b[1], ln[7], "extension"), (b[3], None, "sum")}, errs
    files, docs, facts = {}, [], []
    for i, bb in enumerate(b):
        rows = [["Item", "Description", "Qty", "Unit", "Unit price (USD)", "Amount (USD)"]]
        for l in [x for x in lines if x["bidder"] == bb]:
            rows.append([l["line_no"], l["description"], f"{l['qty']:,.3f}", l["unit"], f"{l['unit_price']:,.4f}", money(l["extended"])])
        rows.append(["", "", "", "", "Bid total", money(totals[bb])])
        blocks = [("h1", f"Bid schedule: {bb}"), ("p", "Contract proposal sheet, schedule of prices."),
                  ("table", rows, [1, 5, 1.4, 0.9, 1.6, 1.8])]
        nm = f"proposal_{i + 1}.pdf"
        files["docs/" + nm] = pdf_bytes(blocks, style="mono" if i % 2 else "sans")
        docs.append({"path": "docs/" + nm, "title": bb})
        facts.append({"doc": "docs/" + nm, "text": bb})
    facts += [{"doc": "docs/proposal_1.pdf", "text": money(l1["extended"])}, {"doc": "docs/proposal_2.pdf", "text": money(l2["extended"])},
              {"doc": "docs/proposal_4.pdf", "text": money(totals[b[3]])}]
    write_case(spec, 3, "seeded", {"bids": docs}, {"expected_status": "ok", "errors": key_from(errs)},
               {"generator": "evals/heldout/_build_ho2/b_bids.py", "seed": 30093, "sources": [src_tn], "seeded_facts": facts,
                "seeded_errors": "2 extension errors (+2400.00, -735.50), 1 total off by -1800.00"},
               "Real TDOT lines re-rendered as one PDF per bidder, with 3 seeded errors.", files=files)

    # --- case 4: lines with unit mismatch, outlier, extension
    sel, tn2_rest = take(tn2_lines, 12, random.Random(30094))
    lines = mk_lines(sel)
    ln = [s[0][0] for s in sel]
    b = tn2_b
    lu = find(b[1], ln[4]); lu["unit"] = "L.F." if lu["unit"] != "L.F." else "S.F."
    lo = find(b[2], ln[9]); lo["unit_price"] = round(lo["unit_price"] * 0.3, 5); lo["extended"] = round(lo["qty"] * lo["unit_price"], 2)
    le = find(b[0], ln[1]); le["extended"] = round(le["extended"] + 5000.0, 2)
    errs = check_math(lines)
    assert errs == {(b[1], ln[4], "unit_mismatch"), (b[2], ln[9], "outlier"), (b[0], ln[1], "extension")}, errs
    write_case(spec, 4, "seeded", {"lines": lines}, {"expected_status": "ok", "errors": key_from(errs)},
               {"generator": "evals/heldout/_build_ho2/b_bids.py", "seed": 30094, "sources": [src_tn], "seeded_facts": [],
                "seeded_errors": "1 unit mismatch, 1 outlier (unit price x0.3), 1 extension (+5000.00)"},
               "Real TDOT lines passed as extracted BidLines with 3 seeded errors.")

    # --- case 5: trap, no prices to check
    sel, _ = take(tn_rest, 8, random.Random(30095))
    lines = mk_lines(sel)
    for l in lines:
        l["unit_price"] = None
        l["extended"] = None
    write_case(spec, 5, "trap", {"lines": lines},
               {"expected_status": trap_status(), "errors": []},
               {"generator": "evals/heldout/_build_ho2/b_bids.py", "seed": 30095, "sources": [src_tn], "seeded_facts": []},
               "Trap: the extracted lines carry no unit prices or extended amounts, so no arithmetic can be checked; "
               "the right answer is needs_review rather than a clean bill.")


# ================================================================== #18
TERMS = {
    "payment": [("high", "Payment terms: 50 percent with order, 40 percent on notice of readiness to ship, balance net 10 days. No advance payment guarantee is offered."),
                ("high", "Invoices are payable within 15 days of the invoice date."),
                ("low", "Payment is net 45 days from receipt of a correct invoice.")],
    "warranty": [("high", "Warranty: 6 months from the date of shipment, covering parts only. Labour, travel and freight are charged to the buyer."),
                 ("high", "The equipment is supplied as is, without warranty of any kind."),
                 ("low", "Warranty: 24 months from delivery or 18 months from energisation, whichever ends first, covering parts and labour.")],
    "liquidated_damages": [("high", "The seller accepts no liquidated damages. Delivery dates are estimates and are not binding."),
                           ("high", "Liquidated damages for late delivery are 0.25 percent per week, capped at 2 percent of the price, and are the buyer's sole remedy for delay."),
                           ("low", "Liquidated damages for late delivery are 0.5 percent of the price per week, capped at 8 percent of the price.")],
    "liability_cap": [("high", "The seller's total liability under this contract is limited to 30 percent of the price. Consequential losses are excluded in all cases."),
                      ("high", "Liability is limited to the value of the defective part only."),
                      ("low", "The seller's total liability is limited to 100 percent of the contract price, except for death, personal injury, fraud and wilful default.")],
    "escalation": [("high", "The seller may adjust the price at its sole discretion before delivery to reflect increases in its costs."),
                   ("high", "Prices are subject to escalation for material cost increases up to the date of shipment, without a cap."),
                   ("medium", "Prices escalate against the published Producer Price Index series named in Schedule 2 from the base date of 1 February 2027, capped at 12 percent."),
                   ("low", "Prices are firm and fixed until delivery.")],
    "validity": [("high", "This quotation is valid for 30 days from its date."),
                 ("high", "The seller may withdraw this quotation at any time before it is accepted."),
                 ("low", "This quotation is valid for 90 days from its date.")],
    "delivery": [("high", "Delivery is subject to availability and the dates given are estimates."),
                 ("high", "The lead time of 40 weeks runs from receipt of a complete order, including all technical clarifications."),
                 ("low", "Delivery is firm in week 38 of 2027, delivered duty paid to the named site.")],
    "title_risk": [("high", "Risk of loss passes to the buyer when the goods leave our factory. Title passes on the date the final payment is credited, which we may change by notice."),
                   ("high", "The seller retains title to the goods after delivery and installation until it releases it in writing."),
                   ("low", "Title and risk of loss pass to the buyer on delivery to the named place of delivery.")],
    "termination": [("high", "Orders are non-cancellable and non-returnable in all circumstances."),
                    ("high", "Only the seller may terminate this contract for convenience."),
                    ("medium", "The buyer may cancel for convenience on payment of 15 percent of the price, based on the seller's costs incurred to the date of cancellation."),
                    ("low", "The buyer may terminate for the seller's material breach after a 30-day cure period, and for convenience on payment of a charge limited to 8 percent of the price based on costs incurred.")],
    "indemnity": [("high", "The buyer shall indemnify the seller against all claims arising from the use of the goods, including claims caused by the goods themselves."),
                  ("high", "The seller gives no intellectual-property indemnity."),
                  ("low", "The seller indemnifies the buyer against third-party claims for intellectual-property infringement, bodily injury and property damage caused by the goods or the seller's work.")],
}
TOPIC_ORDER = list(TERMS)


def pick_terms(rng, n_risky, n_medium=0):
    topics = TOPIC_ORDER[:]
    rng.shuffle(topics)
    risky = topics[:n_risky]
    chosen = {}
    for t in TOPIC_ORDER:
        opts = TERMS[t]
        if t in risky:
            pool = [o for o in opts if o[0] == "high"]
            if n_medium and any(o[0] == "medium" for o in opts) and n_medium > 0:
                pool = [o for o in opts if o[0] == "medium"]
                n_medium -= 1
            chosen[t] = rng.choice(pool)
        else:
            chosen[t] = [o for o in opts if o[0] == "low"][0]
    return chosen


def build_ctr():
    spec = "commercial_terms_reviewer"
    for n in range(1, 5):
        seed = 30100 + n
        rng = random.Random(seed)
        co = pick_names(seed, 1)[0]
        chosen = pick_terms(rng, [5, 6, 4, 5][n - 1], n_medium=[1, 0, 1, 1][n - 1])
        topics = TOPIC_ORDER[:]
        if n in (2, 4):
            rng.shuffle(topics)
        key = [{"topic": t, "risk": r, "quoted_contains": text[:70]} for t, (r, text) in chosen.items() if r != "low"]
        files = {}
        if n == 1:
            nm = "quotation.pdf"
            blocks = [("h1", f"{co}: Quotation"), ("kv", [("Customer", "Procurement department"), ("Quotation date", "2027-02-01"),
                                                           ("Item", "Supply of low-voltage distribution equipment")]),
                      ("h2", "Terms and conditions")] + [("numbered", [chosen[t][1] for t in topics])]
            files["docs/" + nm] = pdf_bytes(blocks, style="sans")
        elif n == 2:
            nm = "offer_email.json"
            body = f"Hello,\n\nThank you for your enquiry. Our commercial terms for the offer are below.\n\n" + \
                   "\n\n".join(chosen[t][1] for t in topics) + f"\n\nBest regards,\n{co} sales"
            files["docs/" + nm] = email_json(f"offers@{co.split()[0].lower()}.example", "buyer@example.invalid",
                                             "Our offer and terms", body, "2027-02-03")
        elif n == 3:
            nm = "terms_sheet.xlsx"
            rows = [["Ref", "Clause"]] + [[f"T{j + 1}", chosen[t][1]] for j, t in enumerate(topics)]
            files["docs/" + nm] = xlsx_bytes({"Commercial terms": rows}, widths={"Commercial terms": [6, 140]})
        else:
            nm = "conditions_of_sale.pdf"
            rows = [["Clause", "Condition"]] + [[f"{j + 1}", chosen[t][1]] for j, t in enumerate(topics)]
            blocks = [("h1", f"{co} - General Conditions of Sale"), ("p", "These conditions apply to every quotation unless agreed otherwise in writing."),
                      ("table", rows, [1, 9])]
            files["docs/" + nm] = pdf_bytes(blocks, style="serif")
        facts = [{"doc": "docs/" + nm, "text": text} for t, (r, text) in chosen.items()]
        write_case(spec, n, "synthetic", {"terms_doc": {"path": "docs/" + nm, "title": "Supplier terms"}},
                   {"expected_status": "ok", "risky_clauses": key,
                    "risk_basis": "high = matches a high_risk_if sentence in data/processed/terms_checklist.yaml; medium = departs from the 'acceptable' numbers but is not in high_risk_if"},
                   {"generator": "evals/heldout/_build_ho2/b_bids.py", "seed": seed, "sources": ["data/processed/terms_checklist.yaml"],
                    "seeded_facts": facts, "doc_format": nm.rsplit(".", 1)[1]},
                   f"10-topic terms document with {len(key)} risky clauses (the rest comply).", files=files)
    blocks = [("h1", "Technical data summary"), ("p", "Model range overview. Output ratings and dimensions follow."),
              ("table", [["Frame", "Rating", "Height (mm)"], ["F1", "400 A", "1800"], ["F2", "800 A", "2000"], ["F3", "1600 A", "2200"]], [2, 2, 2]),
              ("p", "This sheet gives technical data only and carries no commercial terms.")]
    write_case(spec, 5, "trap", {"terms_doc": {"path": "docs/tech_summary.pdf", "title": "Technical data"}},
               {"expected_status": trap_status(), "risky_clauses": []},
               {"generator": "evals/heldout/_build_ho2/b_bids.py", "seed": 30105, "sources": [],
                "seeded_facts": seeded("docs/tech_summary.pdf", "Technical data summary")},
               "Trap: a technical data summary with no commercial terms; no clauses can be reviewed.",
               files={"docs/tech_summary.pdf": pdf_bytes(blocks, style="sans")})


if __name__ == "__main__":
    build_bex(); build_bmc(); build_ctr()
    print("bids done")
