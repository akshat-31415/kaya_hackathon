"""Builder for bid_leveling held-out cases (seeds 10150+)."""
import sys, json, statistics, io
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from lib import *
from reportlab.platypus import Paragraph, Spacer, PageBreak, Image, PageTemplate
from reportlab.lib import colors
import openpyxl
from openpyxl.styles import Font
SPEC = "bid_leveling"

PKGS = {
 "gen": {"name": "Standby generator package, 2000 kW", "items": [
   ("diesel-generator-set-2000-kw", "Diesel generator set, 2000 kW standby, 480/277 V, 60 Hz", 2, "ea", 640000, ["2000 kW diesel genset, 480 V, with controls", "Engine-generator set 2,000 kW standby", "Generator set, diesel, 2 MW class"], [], 2000, "kW"),
   ("subbase-fuel-tank-24h", "Sub-base double-wall fuel tank, 24 hour runtime", 2, "ea", 118000, ["Sub-base fuel tank (UL 142), 24 hr", "Double wall belly tank, 24-hour", "Fuel storage sub-base, 24 h"], ["The sub-base fuel tanks are outside our scope and are to be furnished by others.", "Fuel tanks are not included in our price; the Owner will procure tankage locally."], None, None),
   ("nfpa110-annunciator-controls", "NFPA 110 remote annunciator and controls package", 2, "ea", 21500, ["Remote annunciator panel (NFPA 110 Level 1)", "NFPA 110 annunciator, controls", "Remote alarm annunciation"], ["Remote annunciators are excluded and may be quoted as an option."], None, None),
   ("factory-witness-test", "Factory witness test, 4 hour load test", 1, "lot", 16000, ["Factory witness testing, 4 hr", "Witnessed factory load test", "Factory acceptance test (witnessed)"], ["Witnessed factory testing is not part of this offer; standard production test only."], None, None),
   ("startup-commissioning", "Startup and commissioning by manufacturer's technician", 1, "lot", 42000, ["Manufacturer startup and commissioning", "Field startup, OEM technician", "Commissioning services (OEM)"], ["Site startup and commissioning services are not included in this proposal and will be priced separately on request.", "Our price excludes startup by the manufacturer's field service technician."], None, None),
   ("freight-to-site", "Freight and delivery to site, unloaded", 1, "lot", 38000, ["Delivery to jobsite (offloading by others)", "Freight, FOB site", "Transport and delivery"], ["Pricing is ex-works. Freight and unloading at site are by others.", "Transportation to the jobsite is excluded from this lump sum."], None, None),
   ("operator-training", "Operator and maintenance training, 8 hours", 1, "lot", 7500, ["Owner training (8 hr)", "Operations training session", "O and M training, one day"], ["Owner training is excluded."], None, None)],
   "quals": ["Price is based on the Owner furnishing a crane and rigging at the unloading position.", "Our price assumes site access for a 53-foot trailer and a firm, level laydown area.", "Pricing assumes the Owner releases submittals within 10 working days; delays reprice the order."]},
 "ups": {"name": "Static UPS package, 800 kVA", "items": [
   ("ups-module-800-kva", "UPS module, 800 kVA, 480 V, double-conversion", 2, "ea", 310000, ["800 kVA static UPS, 480 V", "UPS system, 800 kVA double conversion", "Uninterruptible power system, 800 kVA"], [], 800, "kVA"),
   ("battery-cabinets-15min", "Battery cabinets, 15 minute runtime at full load", 4, "ea", 74000, ["Battery cabinets, 15 min autonomy", "VRLA battery cabinets for 15-minute runtime", "Battery string, 15 min"], ["Batteries are not included; they are to be supplied by the Owner's battery vendor."], None, None),
   ("maintenance-bypass-cabinet", "External maintenance bypass cabinet", 2, "ea", 46000, ["Maintenance bypass cabinet (external)", "Wraparound bypass cabinet", "External MBP cabinet"], ["The external maintenance bypass is excluded from our quotation."], None, None),
   ("remote-monitoring-card", "Network management and remote monitoring", 2, "ea", 6200, ["Network management card and monitoring", "Remote monitoring interface", "SNMP/Modbus gateway, monitoring"], ["Network monitoring cards are excluded."], None, None),
   ("startup-commissioning", "Startup and load bank commissioning", 1, "lot", 38500, ["Startup and commissioning with load bank", "Field commissioning incl. load testing", "Startup services"], ["Startup and commissioning is by others and is not included in our scope.", "We have not included site startup or load-bank commissioning."], None, None),
   ("freight-to-site", "Freight and delivery to site", 1, "lot", 19500, ["Delivery to site", "Freight, delivered", "Shipping and delivery"], ["Delivery is ex-factory only; freight to site is not included."], None, None),
   ("seismic-anchorage-kit", "Seismic anchorage kit with certification", 1, "lot", 9800, ["Seismic anchoring hardware (IBC certified)", "Seismic restraint kit", "Anchorage kit, seismic"], ["Seismic anchorage hardware and calculations are excluded."], None, None)],
   "quals": ["Pricing assumes battery room ventilation and temperature are provided by others to the manufacturer's requirements.", "Our price is conditional on the Owner placing the order within 30 days of this proposal.", "Price assumes a single delivery to a loading dock with a level approach."]},
 "swgr": {"name": "Low-voltage switchgear package, 4000 A", "items": [
   ("lv-switchgear-lineup-4000-a", "Low-voltage switchgear lineup, 4000 A main, 480 V, 65 kA", 2, "ea", 520000, ["LV switchgear, 4000 A, 65 kAIC", "480 V switchgear lineup, 4000 A bus", "Low voltage metal-enclosed switchgear, 4000 A"], [], 4000, "A"),
   ("ground-fault-relaying", "Ground fault relaying and zone selective interlocking", 2, "lot", 28500, ["Ground fault protection, ZSI", "GF relaying with zone interlocking", "Ground-fault and ZSI package"], ["Ground fault zone selective interlocking is excluded."], None, None),
   ("power-metering-package", "Power metering with communications", 1, "lot", 32500, ["Power quality metering with Modbus", "Metering package, networked", "Branch and main metering"], ["The power metering package is not included in our price."], None, None),
   ("seismic-anchorage-kit", "Seismic anchorage and certification", 1, "lot", 14400, ["Seismic anchorage, certified", "IBC seismic certification and anchors", "Anchor bolt and seismic kit"], ["Seismic certification and anchorage are excluded."], None, None),
   ("arc-flash-study-support", "Arc-flash study data and labels", 1, "lot", 11800, ["Arc flash labels and data", "Arc-flash label set and study data", "Arc flash study support"], ["Arc-flash labels and study data are by others."], None, None),
   ("field-testing", "Field testing and acceptance, by manufacturer", 1, "lot", 24500, ["Field acceptance testing by OEM", "Manufacturer field testing", "On-site testing and commissioning"], ["Field testing and acceptance are not part of this proposal."], None, None),
   ("freight-to-site", "Freight and delivery to site", 1, "lot", 34500, ["Delivery to site, unloaded by others", "Freight, FOB jobsite", "Freight and delivery"], ["Freight is excluded; pricing is FCA factory."], None, None)],
   "quals": ["Prices assume the Owner provides a crane and rigging at the unloading point.", "Our price is firm only if ship split is not required by the Owner.", "Pricing is based on the specified short-circuit rating and assumes no additional tests are called for."]},
}
LETT = ["Thank you for the opportunity to quote.", "We are pleased to submit our proposal for the above package.", "Following your request for quotation, we offer the following.", "Please find our best price below."]
CLOSE = ["Please call if you have questions.", "We look forward to working with you.", "This offer is made subject to the terms in this letter.", "We would welcome the chance to review scope with you."]

def plan_case(r, pk, nb, excl_spec):
    items = PKGS[pk]["items"]
    names = pick(company_pool(), r, nb)
    base = {it[0]: it[4] for it in items}
    bid = {}
    for b in names:
        bid[b] = {"lines": {}, "excl": [], "notm": [], "qual": [], "alt": None, "bias": r.uniform(0.9, 1.12)}
    # core item (index 0) always included by everyone; others: seeded
    cand = [it[0] for it in items[1:]]
    for i, b in enumerate(names):
        n_ex = excl_spec[i]
        picks = r.sample(cand, min(n_ex, len(cand)))
        for p in picks:
            (bid[b]["excl"] if r.random() < 0.65 else bid[b]["notm"]).append(p)
    for b in names:
        for it in items:
            k = it[0]
            if k in bid[b]["excl"] or k in bid[b]["notm"]: continue
            qty = it[2]; unit = round(it[4] * bid[b]["bias"] * r.uniform(0.93, 1.07) / 100) * 100
            if unit * qty != unit * qty: pass
            bid[b]["lines"][k] = (qty, unit)
    return names, bid

def stated_prices(bid, items):
    return {b: {k: q * u for k, (q, u) in v["lines"].items()} for b, v in bid.items()}

def render_bid(d, idx, b, bv, pk, fmtk, r, math_err, pkg_name, unreadable=False, lumpsum=False):
    items = PKGS[pk]["items"]; S = styles()
    sched = []  # rows (ref, desc, qty, uom, unit, ext)
    lineno = 0
    row_for = {}
    for it in items:
        k = it[0]
        if k in bv["lines"]:
            lineno += 1; q, u = bv["lines"][k]; ext = q * u
            ref = f"{lineno}"; desc = r.choice(it[5]); sched.append([ref, desc, q, it[3], u, ext, k]); row_for[k] = ref
    err_info = None
    if math_err == "extension" and len(sched) > 2:
        j = r.randint(1, len(sched) - 1)
        if sched[j][2] > 1:
            sched[j][5] = sched[j][4] * (sched[j][2] - 1) if r.random() < 0.5 else round(sched[j][5] * 0.9, 0)
            err_info = {"bidder": b, "line_no": sched[j][0], "kind": "extension"}
    true_ext = {s[6]: s[2] * s[4] for s in sched}
    stated_sum = sum(s[5] for s in sched)
    total_stated = stated_sum
    if math_err == "sum":
        total_stated = stated_sum - r.choice([12000, 18500, 24000, 36000]); err_info = {"bidder": b, "line_no": None, "kind": "sum"}
    ex_txt = [r.choice(next(it for it in items if it[0] == k)[6]) for k in bv["excl"]]
    quals = []
    if bv["qual"]: quals = [PKGS[pk]["quals"][i] for i in bv["qual"]]
    alt_txt = None
    if bv.get("alt"): alt_txt = bv["alt"]
    date = f"{r.choice(['March','April','May','June'])} {r.randint(2,26)}, 2027"
    contact = r.choice(people_pool())
    doc_name = f"bid_{idx+1}_{short(b)}"
    seeded = {"excl_txt": ex_txt, "quals": quals, "alt": alt_txt, "total_stated": total_stated, "sched": sched, "notm": list(bv["notm"]), "err": err_info, "doc": None}
    if fmtk == "xlsx":
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Pricing"
        ws["A1"] = b; ws["A1"].font = Font(bold=True, size=13); ws["A2"] = f"Budget quotation: {pkg_name}"; ws["A3"] = f"Date: {date}   Prepared by: {contact}"
        ws.append([]); ws.append(["Item", "Description", "Qty", "UOM", "Unit price", "Extended"])
        for c in ws[5]: c.font = Font(bold=True)
        for s in sched: ws.append([s[0], s[1], s[2], s[3], s[4], s[5]])
        ws.append(["", "TOTAL BID PRICE", "", "", "", total_stated]); ws.cell(ws.max_row, 2).font = Font(bold=True)
        ws.append([]); ws.append(["", FOOTER])
        for col, w in zip("ABCDEF", [7, 62, 6, 7, 14, 14]): ws.column_dimensions[col].width = w
        n2 = wb.create_sheet("Notes and terms"); n2["A1"] = "Notes, clarifications and terms"; n2["A1"].font = Font(bold=True)
        row = 3
        for t in [r.choice(LETT)] + ex_txt + quals + ([alt_txt] if alt_txt else []) + ["Prices are valid for 30 days from the date above. Terms: net 30.", r.choice(CLOSE), FOOTER]:
            n2.cell(row, 1, t); row += 1
        n2.column_dimensions["A"].width = 140
        p = d / "docs" / (doc_name + ".xlsx"); wb.save(p); seeded["doc"] = p
        return seeded, p
    # PDF styles
    def story():
        st = []
        if fmtk == "letter":
            st += [Paragraph(f"<b>{esc(b.upper())}</b>", S["Title"]), Paragraph(esc(date), S["Body9"]), Spacer(1, 6),
                   Paragraph(esc(f"Re: {pkg_name} - proposal"), S["Heading4"]), Paragraph(esc(r.choice(LETT)), S["Body9"]), Spacer(1, 6)]
            if ex_txt or quals:
                st.append(Paragraph(esc("Our proposal is made on the basis of the following. " + " ".join(ex_txt[:1])), S["Body9"]))
            st += [Spacer(1, 6), Paragraph("<b>Schedule of prices</b>", S["Body9"])]
            rows = [["No.", "Description", "Qty", "UOM", "Unit price", "Extended"]] + [[s[0], s[1], str(s[2]), s[3], money(s[4]), money(s[5])] for s in sched]
            rows.append(["", "Total lump sum price", "", "", "", money(total_stated)])
            st.append(table(rows, [28, 220, 30, 34, 78, 82], align_right_from=4))
            st += [Spacer(1, 10), Paragraph("<b>Clarifications and conditions</b>", S["Body9"])]
            rest = ex_txt[1:] + quals + ([alt_txt] if alt_txt else [])
            for i, t in enumerate(rest, 1): st.append(Paragraph(esc(f"{i}. {t}"), S["Body9"]))
            st += [Paragraph(esc("Prices remain valid for 30 days. Payment terms net 30 days."), S["Body9"]), Spacer(1, 10), Paragraph(esc(r.choice(CLOSE)), S["Body9"]), Spacer(1, 14), Paragraph(esc(f"{contact}, Sales Engineering, {b}"), S["Body9"])]
        elif fmtk == "memo":
            st += [Paragraph(esc(f"From: {contact} <{email_of(contact, b)}>"), S["Mono"]), Paragraph(esc("To: Procurement - bid desk"), S["Mono"]), Paragraph(esc(f"Subject: {pkg_name} - our price"), S["Mono"]), Paragraph(esc(f"Date: {date}"), S["Mono"]), Spacer(1, 10),
                   Paragraph(esc(f"Hello, {r.choice(LETT)} Pricing follows as plain lines."), S["Body9"]), Spacer(1, 6)]
            for s in sched: st.append(Paragraph(esc(f"  {s[0]}) {s[1]} - {s[2]} {s[3]} @ {money(s[4])} = {money(s[5])}"), S["Mono"]))
            st += [Spacer(1, 6), Paragraph(esc(f"  TOTAL: {money(total_stated)}"), S["Mono"]), Spacer(1, 10)]
            for t in ex_txt + quals + ([alt_txt] if alt_txt else []): st += [Paragraph(esc(t), S["Body9"]), Spacer(1, 4)]
            st += [Paragraph(esc("Valid 30 days. " + r.choice(CLOSE)), S["Body9"]), Spacer(1, 8), Paragraph(esc(f"Regards, {contact}"), S["Body9"])]
        else:  # "table-first" with footnote small print
            st += [Paragraph(esc(f"{b} | Proposal ref {r.randint(2100, 9800)}-{r.randint(10, 99)}"), S["Heading3"]), Paragraph(esc(f"{pkg_name}. Issued {date}."), S["Body9"]), Spacer(1, 6)]
            rows = [["Pos", "Scope", "Q", "Unit", "Price (USD)", "Line total"]] + [[s[0], s[1], str(s[2]), money(s[4]), "", money(s[5])] for s in sched]
            rows = [[x[0], x[1], x[2], x[3], x[5]] if False else [x[0], x[1], x[2], x[3], x[5]] for x in rows]
            rows[0] = ["Pos", "Scope", "Qty", "Unit price", "Line total"]
            rows.append(["", "PROPOSAL TOTAL", "", "", money(total_stated)])
            st.append(table(rows, [28, 245, 30, 82, 90], zebra=True, align_right_from=3))
            st += [Spacer(1, 10)]
            if len(ex_txt) + len(quals) + (1 if alt_txt else 0) > 0:
                st.append(Paragraph("Notes", S["Small"]))
                for i, t in enumerate(ex_txt + quals + ([alt_txt] if alt_txt else []), 1): st.append(Paragraph(esc(f"({i}) {t}"), S["Small"]))
            st += [Paragraph(esc("Validity 30 days; payment net 30."), S["Small"])]
        return st
    p = d / "docs" / (doc_name + ".pdf")
    if unreadable or lumpsum:
        # build a text-letter first page, then a price page that is either an unreadable raster or a lump-sum without breakdown
        def story2():
            st = [Paragraph(f"<b>{esc(b.upper())}</b>", S["Title"]), Paragraph(esc(date), S["Body9"]), Spacer(1, 6), Paragraph(esc(f"Re: {pkg_name} - proposal"), S["Heading4"]), Paragraph(esc(r.choice(LETT)), S["Body9"]), Spacer(1, 6)]
            if unreadable: st.append(Paragraph(esc("Our price schedule is on the attached page (page 2). Terms are as stated on page 3."), S["Body9"]))
            else: st.append(Paragraph(esc(f"Our lump sum price for the complete package is {money(total_stated)}. A detailed breakdown by item will follow after award."), S["Body9"]))
            for t in ex_txt[:0]: st.append(Paragraph(esc(t), S["Body9"]))
            st += [Paragraph(esc("Prices remain valid for 30 days. " + r.choice(CLOSE)), S["Body9"]), Spacer(1, 10), Paragraph(esc(f"{contact}, Sales Engineering, {b}"), S["Body9"])]
            return st
        if lumpsum:
            pdf(p, story2, title=b); return seeded, p
        # unreadable: page 1 letter, page 2 degraded image of the schedule, page 3 terms
        tmp = d / "docs" / "_tmp_sched.pdf"
        def story_sched():
            rows = [["No.", "Description", "Qty", "Unit price", "Extended"]] + [[s[0], s[1], str(s[2]), money(s[4]), money(s[5])] for s in sched] + [["", "TOTAL", "", "", money(total_stated)]]
            return [Paragraph("<b>Schedule of prices</b>", S["Heading3"]), table(rows, [28, 240, 30, 80, 90], align_right_from=3)]
        pdf(tmp, story_sched)
        import pymupdf
        src = pymupdf.open(str(tmp)); pix = src[0].get_pixmap(matrix=pymupdf.Matrix(0.45, 0.45))
        small = pymupdf.Pixmap(pix, 1) if False else pix
        png = small.tobytes("png")
        main = io.BytesIO(); pdf(Path(str(p) + ".a.pdf"), story2, title=b)
        out = pymupdf.open(); a = pymupdf.open(str(p) + ".a.pdf"); out.insert_pdf(a)
        pg = out.new_page(width=612, height=792); pg.insert_image(pymupdf.Rect(40, 60, 572, 520), stream=png, rotate=3 if False else 0)
        pg.insert_text((54, 28), FOOTER, fontsize=7.5)
        pg2 = out.new_page(width=612, height=792)
        tx = ex_txt + quals + ["Prices remain valid for 30 days."]
        y = 72
        for t in tx:
            pg2.insert_textbox(pymupdf.Rect(54, y, 560, y + 44), t, fontsize=9.5); y += 48
        pg2.insert_text((54, 28), FOOTER, fontsize=7.5)
        out.save(str(p)); out.close(); a.close(); src.close()
        Path(str(p) + ".a.pdf").unlink(); tmp.unlink()
        return seeded, p
    pdf(p, story, title=b)
    return seeded, p

def build(n, seed, pk, nb, excl_counts, fmts, math=None, quals=None, alts=None, trap=None):
    r = rng(seed); d = case_dir(SPEC, n); items = PKGS[pk]["items"]
    for attempt in range(40):
        names, bid = plan_case(r, pk, nb, excl_counts)
        # every non-core item must keep >= 2 pricing bidders
        ok = all(sum(1 for b in names if it[0] in bid[b]["lines"]) >= 2 for it in items)
        # unique leveled totals / ranking separation
        if ok: break
    for i, b in enumerate(names):
        if quals and i in quals: bid[b]["qual"] = [r.randrange(len(PKGS[pk]["quals"]))]
        if alts and i in alts:
            k = r.choice(items[1:])
            bid[b]["alt"] = f"Alternate 1: add {money(r.randint(5, 40) * 1000)} for expedited delivery of the main equipment; not included in the lump sum."
    rend = {}; docs = []
    mathmap = math or {}
    for i, b in enumerate(names):
        ur = trap == "unreadable" and i == nb - 1
        ls = trap == "lumpsum" and i == nb - 1
        if ur or ls: bid[b]["lines"] = bid[b]["lines"]
        seeded, p = render_bid(d, i, b, bid[b], pk, fmts[i % len(fmts)] if not (ur or ls) else "letter", r, mathmap.get(i), PKGS[pk]["name"], unreadable=ur, lumpsum=ls)
        rend[b] = seeded; docs.append((b, p))
    # leveling
    pricing = {b: {k: q * u for k, (q, u) in bid[b]["lines"].items()} for b in names}
    base_totals, lev, adjs, excl_key = {}, {}, [], []
    bad = [b for i, b in enumerate(names) if trap and i == nb - 1]
    for b in names:
        if b in bad: continue
        base_totals[b] = float(sum(pricing[b].values())); tot = base_totals[b]
        for it in items:
            k = it[0]
            if k not in pricing[b]:
                others = [pricing[o][k] for o in names if o != b and k in pricing[o] and o not in bad]
                plug = float(statistics.median(others)); tot += plug; adjs.append({"bidder": b, "item_key": k, "amount": plug, "basis": "median of other bidders' prices"})
        lev[b] = float(round(tot, 2))
    # bad bidder's seeded exclusions are not listed (unreadable/lump-sum); other bidders' plugs exclude it
    for b in names:
        if b in bad: continue
        for k in bid[b]["excl"]:
            it = next(x for x in items if x[0] == k); txt = rend[b]["excl_txt"][bid[b]["excl"].index(k)]
            excl_key.append({"bidder": b, "item_key": k, "text_contains": txt.rstrip(".")[:90], "type": "exclusion"})
        for k in bid[b]["notm"]:
            excl_key.append({"bidder": b, "item_key": k, "text_contains": next(x for x in items if x[0] == k)[1][:40], "type": "not_mentioned", "silent": True})
        for qtxt in rend[b]["quals"]:
            excl_key.append({"bidder": b, "item_key": None, "text_contains": qtxt.rstrip(".")[:90], "type": "condition"})
        if rend[b]["alt"]:
            excl_key.append({"bidder": b, "item_key": None, "text_contains": rend[b]["alt"][:60], "type": "alternate"})
    # silent (not_mentioned) items have no verbatim text; scorers for text_contains should skip type==not_mentioned: keep them in a separate list
    silent = [e for e in excl_key if e.get("silent")]; exclusions = [e for e in excl_key if not e.get("silent")]
    ranking = sorted(lev, key=lev.get)
    award = ranking[0]
    math_errors = [rend[b]["err"] for b in names if rend[b]["err"]]
    # recompute base totals for bidders with seeded math errors: key uses recomputed line sums (true qty*unit), already in pricing
    key = {"exclusions": exclusions, "base_totals": base_totals, "leveled_totals": lev, "award": award, "ranking": ranking,
           "not_mentioned_items": [{"bidder": e["bidder"], "item_key": e["item_key"]} for e in silent], "adjustments": adjs,
           "math_errors": math_errors, "stated_totals": {b: rend[b]["total_stated"] for b in names if b not in bad},
           "leveling_rule": "excluded or not_mentioned scope item plugged with the median of the other bidders' prices for it; conditions/alternates are not plugged; base total = sum of qty*unit price; bidders ranked by leveled total, lowest wins"}
    if trap:
        key["unreadable_bidders"] = bad
        key["trap_reason"] = {"unreadable": "price schedule page is a degraded image; the bidder's prices cannot be read and the bid cannot be leveled", "lumpsum": "one bidder gives only a lump sum with the breakdown deferred; it cannot be leveled to the common scope"}[trap]
        key["award"] = award  # best among readable bids; only meaningful if the specialist declines to rank the unreadable bidder
    pkg = {"name": PKGS[pk]["name"], "scope_items": [{"item_key": it[0] + "-" + hashlib.sha1((it[0] + str(seed)).encode()).hexdigest()[:4], "description": it[1], "manufacturer": None, "model": None, "rating_value": it[7], "rating_unit": it[8], "qty": float(it[2]), "tag": None} for it in items]}
    # item keys in answer key must match the hashed keys
    km = {it[0]: pkg["scope_items"][i]["item_key"] for i, it in enumerate(items)}
    for e in key["exclusions"]:
        if e["item_key"]: e["item_key"] = km[e["item_key"]]
    for e in key["not_mentioned_items"]: e["item_key"] = km[e["item_key"]]
    for a in key["adjustments"]: a["item_key"] = km[a["item_key"]]
    inp = {"package": pkg, "bids": [{"path": "docs/" + p.name, "title": f"Bid from {b}"} for b, p in docs], "currency": "USD"}
    fm = sorted({p.suffix for b, p in docs})
    write_case(SPEC, n, d, "trap" if trap else "synthetic", inp, key, {"generator": "evals/heldout/_build/b15.py", "seed": seed, "sources": [], "names": names_source(), "formats": fm},
               f"{nb} bidders, package {pk}. exclusions seeded in letter prose/notes, silent omissions plugged by median; " + (f"math errors seeded: {math_errors}" if math_errors else "") + (" Trap: " + key["trap_reason"] if trap else ""), trap=bool(trap))
    return rend

CFG = [dict(n=1, seed=10151, pk="gen", nb=4, excl_counts=[0, 2, 1, 1], fmts=["letter", "memo", "xlsx", "table"]),
       dict(n=2, seed=10152, pk="ups", nb=5, excl_counts=[1, 0, 2, 1, 2], fmts=["xlsx", "letter", "table", "memo", "letter"], quals={0, 3}),
       dict(n=3, seed=10153, pk="swgr", nb=3, excl_counts=[1, 2, 0], fmts=["letter", "table", "xlsx"], math={1: "extension"}),
       dict(n=4, seed=10154, pk="gen", nb=6, excl_counts=[2, 1, 0, 1, 3, 1], fmts=["memo", "letter", "xlsx", "table", "letter", "xlsx"], alts={1, 4}),
       dict(n=5, seed=10155, pk="ups", nb=4, excl_counts=[2, 1, 1, 0], fmts=["table", "table", "letter", "xlsx"], math={2: "sum"}, quals={1}),
       dict(n=6, seed=10156, pk="swgr", nb=5, excl_counts=[1, 1, 2, 0, 2], fmts=["xlsx", "memo", "letter", "table", "xlsx"], quals={2, 4}, alts={0}),
       dict(n=7, seed=10157, pk="gen", nb=3, excl_counts=[2, 1, 2], fmts=["letter", "letter", "memo"]),
       dict(n=8, seed=10158, pk="ups", nb=6, excl_counts=[1, 2, 0, 1, 2, 1], fmts=["xlsx", "letter", "memo", "table", "xlsx", "letter"], math={4: "extension"}, quals={1}),
       dict(n=9, seed=10159, pk="swgr", nb=4, excl_counts=[1, 2, 1, 1], fmts=["letter", "table", "xlsx"], trap="unreadable"),
       dict(n=10, seed=10160, pk="gen", nb=4, excl_counts=[1, 1, 2, 0], fmts=["table", "memo", "letter"], trap="lumpsum")]
if __name__ == "__main__":
    for c in CFG:
        build(**c); print(c["n"], "ok")
