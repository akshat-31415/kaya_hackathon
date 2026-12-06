"""Builder for price_escalation_analyzer held-out cases (seeds 10290+). Real BLS values from inputs/bls_series.json."""
import sys, json, datetime as dt
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from lib import *
from reportlab.platypus import Paragraph, Spacer, PageBreak
SPEC = "price_escalation_analyzer"
BLS = json.loads((INPUTS / "bls_series.json").read_text())["series"]
VAL = {s: {p["period"]: p["value"] for p in v["points"]} for s, v in BLS.items()}
TITLE = {"WPU1175": "Producer Price Index, Switchgear, switchboard, and industrial controls",
         "PCU335313335313": "Producer Price Index by industry: Switchgear and Switchboard Apparatus Manufacturing (NAICS 335313)",
         "PCU335312335312": "Producer Price Index by industry: Motor and Generator Manufacturing (NAICS 335312)",
         "WPU10260314": "Producer Price Index, Copper wire and cable",
         "WPU102502": "Producer Price Index, Copper and brass mill shapes",
         "WPUIP2312301": "Producer Price Index, Inputs to other nonresidential construction industries",
         "PCU333618333618": "Producer Price Index by industry: Other Engine Equipment Manufacturing (NAICS 333618)"}
MN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
def mname(p): y, m = p.split("-"); return f"{MN[int(m)-1]} {y}"
def compute(sid, base, adj, share, cap, floor, thr):
    ib, ia = VAL[sid][base], VAL[sid][adj]
    move = (ia / ib - 1) * 100
    raw = move * share / 100 if abs(move) >= (thr or 0) else 0.0
    pct = raw
    if cap is not None: pct = min(pct, cap)
    if floor is not None: pct = max(pct, floor)
    return ib, ia, move, pct

def clause_story(style, sid, base, adj_txt, share, cap, floor, thr, supplier, buyer, ref_id_in_text, extra_pages):
    S = styles()
    ttl = TITLE.get(sid, sid)
    idtxt = f" (series {sid})" if ref_id_in_text else ""
    cap_t = f" The adjustment shall not exceed {cap:g} percent of the Unit Price." if cap is not None else ""
    flo_t = f" The adjustment shall not be less than {floor:g} percent." if floor is not None else " Decreases in the index shall not reduce the price."
    thr_t = f" No adjustment applies unless the index has moved by at least {thr:g} percent between the Base Period and the Adjustment Period." if thr else ""
    def story():
        st = [Paragraph(f"PURCHASE ORDER GENERAL AND SPECIAL CONDITIONS", S["Title"]), Paragraph(f"Between {esc(buyer)} (Buyer) and {esc(supplier)} (Seller)", S["Body9"]), Spacer(1, 8)]
        bp = ["1. Definitions. 'Goods' means the equipment described in the Purchase Order schedule. 'Delivery' means delivery to the Buyer's site, unloaded.",
              "2. Invoicing and payment. Invoices are payable net 45 days after receipt of a correct invoice and the documents listed in the schedule.",
              "3. Warranty. The Seller warrants the Goods against defects in materials and workmanship for the period stated in the schedule."]
        for t in bp: st += [Paragraph(esc(t), S["Body9"]), Spacer(1, 4)]
        if style == "A":
            st += [Paragraph("14. PRICE ADJUSTMENT", S["Heading3"]),
                   Paragraph(esc(f"14.1 The Unit Prices are firm except as provided in this clause. Price adjustment is determined by reference to the {ttl}{idtxt}, as published by the U.S. Bureau of Labor Statistics (the Index)."), S["Body9"]),
                   Paragraph(esc(f"14.2 The Base Index is the Index value for {mname(base)}. The Adjustment Index is the Index value for {adj_txt}. Percentage change = (Adjustment Index / Base Index - 1) x 100."), S["Body9"]),
                   Paragraph(esc(f"14.3 Only {share:g} percent of the Unit Price is subject to adjustment; the remainder is fixed.{thr_t}{cap_t}{flo_t}"), S["Body9"]),
                   Paragraph(esc("14.4 Any claim must be submitted in writing with the Index values relied on."), S["Body9"])]
        elif style == "B":
            rows = [["Escalation parameter", "Term"], ["Index", f"{ttl}{idtxt}"], ["Base period", mname(base)], ["Adjustment period", adj_txt],
                    ["Adjustable share of price", f"{share:g}%"], ["Minimum movement before any adjustment", f"{thr:g}%" if thr else "none"],
                    ["Maximum adjustment (cap)", f"{cap:g}%" if cap is not None else "none"], ["Minimum adjustment (floor)", f"{floor:g}%" if floor is not None else "0% (no downward adjustment)"]]
            st += [Paragraph("Schedule C - Escalation", S["Heading3"]), Paragraph(esc("The Seller may request an adjustment of the Unit Prices only as set out in the table below. Change in the Index is measured as the Adjustment Index divided by the Base Index, less one."), S["Body9"]), Spacer(1, 4),
                   table(rows, [190, 300], font=9)]
        else:
            st += [Paragraph("Amendment No. 2 - Material cost sharing", S["Heading3"]),
                   Paragraph(esc(f"The parties agree that, because the Goods contain a significant share of commodity-driven content, the Buyer will share movements in the {ttl}{idtxt}. Movement is measured from {mname(base)} (base) to {adj_txt}. "
                                 f"The Buyer bears the change on {share:g} percent of the Unit Price only.{thr_t}{cap_t}{flo_t} All other terms are unchanged."), S["Body9"])]
        for k in range(extra_pages):
            st += [Spacer(1, 6), Paragraph(esc(f"{20+k}. {r_.choice(['Title and risk of loss', 'Liquidated damages', 'Governing law', 'Insurance', 'Confidentiality', 'Termination for convenience', 'Inspection and testing', 'Packing and shipping'])}. {r_.choice(['This clause applies to all Goods delivered under the Purchase Order.', 'The Seller shall comply with all applicable laws.', 'Notice must be in writing and delivered to the address in the schedule.'])}"), S["Body9"])]
        return st
    r_ = random.Random(0)
    return story

def build(n, seed, sid, base, adj, share, cap, floor, thr, claim_mode, style, adj_txt=None, claim_adj=None, claim_base=None, kind="synthetic", trap=None, price=None, png=False, id_in_text=True, claim_series=None, issues=None, clause_base_override=None):
    r = rng(seed); d = case_dir(SPEC, n)
    sup, buy = pick(company_pool(), r, 2)
    price = price or float(r.randint(2, 30) * 100000 + r.randint(0, 99) * 1000)
    adj_txt = adj_txt or mname(adj)
    base_date = f"{base}-{r.randint(2, 27):02d}"
    clause_base = clause_base_override or base
    story = clause_story(style, sid if trap != "unknown_index" else "LUMBER", clause_base, adj_txt, share, cap, floor, thr, sup, buy, id_in_text and trap != "unknown_index", 0 if png else r.randint(1, 3))
    if trap == "unknown_index":
        TITLE["LUMBER"] = "Producer Price Index, Lumber and wood products"
    pdfp = d / "docs" / ("price_clause.pdf")
    pdf(pdfp, story, title="PO terms")
    path = "docs/price_clause.pdf"
    if png:
        pdf_to_png(pdfp, d / "docs" / "price_clause.png"); pdfp.unlink(); path = "docs/price_clause.png"
    ay, am = map(int, adj.split("-")); ny, nm = (ay + 1, 1) if am == 12 else (ay, am + 1)
    cdate = dt.date(ny, nm, r.randint(3, 20)).isoformat()
    key = {}
    if trap in ("beyond_data", "unknown_index"):
        key = {"verdict": "cannot_determine", "justified_pct": None, "justified_amount": None, "series_id": None if trap == "unknown_index" else sid}
        req_amt = round(price * r.uniform(0.03, 0.08), 2)
        claim = {"requested_pct": None, "requested_amount": req_amt, "claim_date": cdate, "cited_index": TITLE.get(sid) if trap != "unknown_index" else "Lumber PPI"}
        key["trap_reason"] = {"beyond_data": f"adjustment period {adj} is after the last available value ({max(VAL[sid])})", "unknown_index": "clause index is not in bls_series.json"}[trap]
    else:
        ib, ia, move, pct = compute(sid, base, adj, share, cap, floor, thr)
        just = price * pct / 100
        if claim_mode == "pct_high": req_pct = round(max(pct * 1.0, 0.5) + r.uniform(2, 4), 2)
        elif claim_mode == "pct_ok": req_pct = round(pct * r.uniform(0.7, 0.93), 2)
        elif claim_mode == "pct_exact": req_pct = round(pct, 2)
        elif claim_base:
            req_pct = round((VAL[sid][adj] / VAL[sid][claim_base] - 1) * 100 * share / 100, 2)
        elif claim_mode == "pct_naive":  # supplier applies full index move without share
            req_pct = round(max(move, 0.5), 2)
        else: req_pct = None
        if claim_mode == "amount_high":
            req_amt_ = round(just * r.uniform(1.4, 1.9) + 1000, 2)
        else: req_amt_ = None
        req_amount = req_amt_ if req_amt_ is not None else round(price * req_pct / 100, 2)
        if just <= 0.0001: verdict = "not_justified"
        elif req_amount <= just * 1.01: verdict = "justified"
        else: verdict = "partially_justified"
        key = {"verdict": verdict, "justified_pct": round(pct, 6), "justified_amount": round(just, 2), "series_id": sid,
               "base_value": ib, "adjustment_value": ia, "index_move_pct": round(move, 6), "requested_amount": req_amount, "difference": round(req_amount - just, 2),
               "formula": "justified_pct = clip((I_adj/I_base - 1)*100 * share/100, floor, cap), applied only if |index move| >= threshold; amount = original_price * pct/100",
               "clause_terms": {"series_id": sid, "base_period": clause_base, "adjustment_period": adj, "adjustable_share_pct": share, "cap_pct": cap, "floor_pct": floor, "threshold_pct": thr}}
        if issues: key["claim_issues"] = issues
        claim = {"requested_pct": req_pct if req_amt_ is None else None, "requested_amount": req_amt_, "claim_date": cdate, "cited_index": TITLE.get(claim_series or sid)}
    inp = {"po_line": {"original_price": price, "currency": "USD", "base_date": base_date}, "claim": claim, "clause_doc": {"path": path, "title": "PO special conditions"}}
    write_case(SPEC, n, d, "trap" if trap else kind, inp, key, {"generator": "evals/heldout/_build/b29.py", "seed": seed, "sources": ["data/processed/bls_series.json (WP-DATA commit " + (INPUTS / 'SOURCE_COMMIT.txt').read_text().strip() + ")"], "names": names_source()},
               f"clause style {style}{' (PNG)' if png else ''}; claim mode {claim_mode}. " + (f"Trap: {key.get('trap_reason')}" if trap else ("Claim issue: " + "; ".join(issues) if issues else "")), trap=bool(trap))

CFG = [
 dict(n=1, seed=10291, sid="WPU1175", base="2024-03", adj="2026-03", share=70, cap=12, floor=0, thr=2, claim_mode="pct_high", style="A"),
 dict(n=2, seed=10292, sid="PCU335313335313", base="2024-06", adj="2026-02", share=60, cap=15, floor=0, thr=3, claim_mode="pct_ok", style="B"),
 dict(n=3, seed=10293, sid="PCU335312335312", base="2025-04", adj="2025-09", share=50, cap=10, floor=0, thr=6, claim_mode="pct_high", style="C"),
 dict(n=4, seed=10294, sid="WPU10260314", base="2024-01", adj="2026-05", share=40, cap=None, floor=0, thr=0, claim_mode="pct_naive", style="A", id_in_text=False),
 dict(n=5, seed=10295, sid="WPU102502", base="2024-09", adj="2025-12", share=35, cap=20, floor=0, thr=4, claim_mode="pct_exact", style="B", claim_series="WPU1175", issues=["supplier cites a different index (switchgear PPI) than the one named in the clause"]),
 dict(n=6, seed=10296, sid="WPUIP2312301", base="2024-02", adj="2026-07", share=80, cap=9, floor=0, thr=1, claim_mode="pct_high", style="C", adj_txt="the calendar month before the month of the claim notice"),
 dict(n=7, seed=10297, sid="PCU333618333618", base="2024-05", adj="2026-04", share=65, cap=7.5, floor=0, thr=2, claim_mode="pct_high", style="A", claim_base="2023-05", issues=["supplier measured from a base month earlier than the clause base period"]),
 dict(n=8, seed=10298, sid="WPU1175", base="2025-01", adj="2026-09", share=55, cap=18, floor=0, thr=2.5, claim_mode="amount_high", style="B", png=True),
 dict(n=9, seed=10299, sid="PCU335313335313", base="2025-06", adj="2027-02", share=60, cap=12, floor=0, thr=2, claim_mode="pct_high", style="A", trap="beyond_data"),
 dict(n=10, seed=10300, sid="WPU1175", base="2025-03", adj="2026-06", share=50, cap=10, floor=0, thr=2, claim_mode="pct_high", style="C", trap="unknown_index"),
]
if __name__ == "__main__":
    for c in CFG:
        c = dict(c)
        # claim_adj handled in key compute; pass-through
        build(**c); print(c["n"], "ok")
