"""Builder for submittal_compliance held-out cases (seeds 10210+). Requirements anchored on real UFGS 26 32 15 / 26 12 19 / 26 36 23 paragraphs."""
import sys, json, re, shutil
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from lib import *
import pymupdf
from reportlab.platypus import Paragraph, Spacer, PageBreak
import openpyxl
SPEC = "submittal_compliance"
DS = RAW / "datasheets"

def R(i, ref, text, param, value=None, unit=None, comp="text", mand=True, vmax=None):
    return {"req_id": f"REQ-{i:02d}", "section_ref": ref, "text": text, "category": "performance" if comp != "text" else "compliance", "parameter": param,
            "value": value, "unit": unit, "comparator": comp, "value_max": vmax, "mandatory": mand, "evidence_id": None}

def edit_pdf(src, dst, page, old, new):
    d = pymupdf.open(str(src)); pg = d[page]
    rects = pg.search_for(old); assert rects, f"{old} not found"
    for rc in rects:
        pg.add_redact_annot(rc, text=new, fontsize=9, fill=(1, 1, 1))
    pg.apply_redactions(); d.save(str(dst), garbage=3, deflate=True); d.close()
    return {"file": Path(src).name, "page": page + 1, "old": old, "new": new}

def degrade_pdf(src_pdf, dst, zoom=0.30):
    s = pymupdf.open(str(src_pdf)); out = pymupdf.open()
    for pg in s:
        pix = pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
        p2 = out.new_page(width=612, height=792); p2.insert_image(pymupdf.Rect(30, 30, 582, 740), stream=pix.tobytes("png"))
        p2.insert_text((54, 780), FOOTER, fontsize=7.5)
    out.save(str(dst)); out.close(); s.close()

def sheet_pdf(path, maker, model, title, rows, layout, extra_lines=()):
    S = styles()
    def story():
        st = [Paragraph(esc(f"{maker}"), S["Title"]), Paragraph(esc(f"{title} - model {model}"), S["Heading3"]), Paragraph("Product data sheet", S["Small"]), Spacer(1, 8)]
        if layout == "table":
            grp = {}
            for sec, lab, val in rows: grp.setdefault(sec, []).append([lab, val])
            for sec, rr in grp.items():
                st += [Paragraph(f"<b>{esc(sec)}</b>", S["Body9"]), table([["Parameter", "Value"]] + rr, [250, 240], zebra=True, font=8.5), Spacer(1, 8)]
        else:
            cur = None
            for sec, lab, val in rows:
                if sec != cur: st += [Spacer(1, 4), Paragraph(f"<b>{esc(sec.upper())}</b>", S["Body9"])]; cur = sec
                st.append(Paragraph(esc(f"• {lab}: {val}"), S["Body9"]))
        for t in extra_lines: st += [Spacer(1, 6), Paragraph(esc(t), S["Small"])]
        return st
    pdf(path, story, title=f"{maker} {model}")

def coin_model(r, maker, rating):
    return "".join(w[0] for w in maker.split()[:2]).upper() + f"{r.choice('KMRX')}-{rating}{r.choice('DGE')}"

def mk_sheet_case(n, seed, kind_doc, title, req_defs, rows_for, fmt, notes, trap=None, extra_docs=None):
    pass

def run_checks(text, checks):
    for (req_id, status, present_pat, absent_pat) in checks:
        if status in ("complies", "deviates"):
            assert re.search(present_pat, text, re.I | re.S), (req_id, present_pat)
        else:
            assert not re.search(absent_pat, text, re.I | re.S), (req_id, "should be absent", absent_pat)

GEN_REQS = {
 "P": lambda i, v: R(i, "26 32 15 2.1.3", f"Power ratings must be in accordance with EGSA 101P. Standby output must be not less than {v} kW.", "standby output power", str(v), "kW", "min"),
 "F": lambda i: R(i, "26 32 15 2.1.2", "Generator set frequency must be 60 Hz.", "frequency", "60", "Hz", "eq"),
}

def finish(n, seed, d, key_items, wrong, reqs, docs, prov_extra, notes, kind, trap=False, seeded_facts=(), absent=()):
    key = {"items": key_items, "wrong_product": wrong, "counts": {s: sum(1 for x in key_items if x["status"] == s) for s in ("complies", "deviates", "missing", "not_applicable")}}
    inp = {"requirements": reqs, "spec_doc": None, "submittal_docs": [{"path": p, "title": t} for p, t in docs]}
    prov = {"generator": "evals/heldout/_build/b21.py", "seed": seed, "sources": prov_extra.pop("sources", []), "names": names_source(), "seeded_facts": list(seeded_facts), "absent_patterns": list(absent)}
    prov.update(prov_extra)
    write_case(SPEC, n, d, kind, inp, key, prov, notes, trap=trap)

def items_from(reqs, statuses):
    return [{"req_id": r["req_id"], "section_ref": r["section_ref"], "parameter": r["parameter"], "status": s} for r, s in zip(reqs, statuses)]

# ---------------- real-sheet cases ----------------
def real_case(n, seed, src_name, reqs, statuses, checks, edit=None, notes=""):
    d = case_dir(SPEC, n); src = DS / src_name; dst = d / "docs" / src_name; prov = {"sources": [f"data/raw/datasheets/{src_name}"]}
    if edit:
        diff = edit_pdf(src, dst, *edit); prov["seeded_edits"] = [diff]
    else:
        shutil.copy(src, dst)
    text = pdf_text(dst)
    run_checks(text, checks)
    facts = [c[2] for c in checks if c[1] != "missing"]
    finish(n, seed, d, items_from(reqs, statuses), False, reqs, [("docs/" + src_name, src_name)], prov, notes, "seeded" if edit else "real",
           seeded_facts=[], absent=[c[3] for c in checks if c[1] == "missing"])

def case1():
    reqs = [R(1, "26 32 15 2.1.3", "Power ratings must be in accordance with EGSA 101P. Standby output must be not less than 2250 kW.", "standby output power", "2250", "kW", "min"),
            R(2, "26 32 15 2.1.2", "Generator set frequency must be 60 Hz.", "frequency", "60", "Hz", "eq"),
            R(3, "26 32 15 2.1.2.1", "Engine must be certified to meet EPA standards of 40 CFR 60 Subpart IIII; EPA Tier 2 or better.", "EPA emissions certification", "Tier 2", None, "text"),
            R(4, "26 32 15 2.16.3", "RMS of all harmonics must be less than 5.0 percent of the fundamental at rated output.", "total harmonic distortion", "5.0", "%", "max"),
            R(5, "26 32 15 2.1.4", "Steady-state frequency regulation must not exceed plus or minus 0.5 percent.", "frequency regulation steady state", "0.5", "%", "max"),
            R(6, "26 32 15 2.1.1", "Engine rated speed must not exceed 1800 rpm.", "rated engine speed", "1800", "rpm", "max"),
            R(7, "26 32 15 2.3", "Sound pressure level of the open set must not exceed 85 dB(A) at 7 m.", "sound pressure level at 7 m", "85", "dB(A)", "max"),
            R(8, "26 32 15 2.8.2", "Engine-generator set must operate at a maximum ambient temperature of at least 50 degrees C.", "maximum operating ambient temperature", "50", "degC", "min"),
            R(9, "26 32 15 2.16.3", "Alternator insulation must be Class H.", "alternator insulation class", "H", None, "text"),
            R(10, "26 32 15 2.1.3", "Prime-rated output must be not less than 1800 kW.", "prime output power", "1800", "kW", "min"),
            R(11, "26 32 15 2.16.3", "Any one harmonic must be less than 3.0 percent of the fundamental.", "individual harmonic distortion", "3.0", "%", "max")]
    st = ["deviates", "complies", "complies", "complies", "deviates", "complies", "missing", "complies", "complies", "complies", "missing"]
    ch = [(1, "deviates", r"2,000 kW", ""), (2, "complies", r"60 Hz", ""), (3, "complies", r"Tier 2", ""), (4, "complies", r"<5%", ""),
          (5, "deviates", r"0\.75%", ""), (6, "complies", r"1,800", ""), (7, "missing", "", r"dB\(A\)|dBA|sound pressure"), (8, "complies", r"122 \(50\)", ""),
          (9, "complies", r"Insulation Class - Stator\s+H", ""), (10, "complies", r"1,800 kW", ""), (11, "missing", "", r"individual harmonic|any one harmonic")]
    real_case(1, 10211, "generac_MD2000.pdf", reqs, st, ch, edit=(3, "±0.25%", "±0.75%"), notes="Real Generac MD2000 sheet with one seeded edit (steady-state frequency regulation changed). Requirements chosen so every status is known by construction.")

def case2():
    reqs = [R(1, "26 32 15 2.1.3", "Standby output must be not less than 3000 kW.", "standby output power", "3000", "kW", "min"),
            R(2, "26 32 15 2.1.2", "Generator set frequency must be 60 Hz.", "frequency", "60", "Hz", "eq"),
            R(3, "26 32 15 2.1.2", "Generator voltage must include 480 V three-phase.", "output voltage", "480", "V", "eq"),
            R(4, "26 32 15 2.1.1", "Engine rated speed must not exceed 1800 rpm.", "rated engine speed", "1800", "rpm", "max"),
            R(5, "26 32 15 2.3", "Sound pressure level of the open set must not exceed 85 dB(A) at 7 m.", "sound pressure level at 7 m", "85", "dB(A)", "max"),
            R(6, "26 32 15 2.16.3", "RMS of all harmonics must be less than 5.0 percent of the fundamental.", "total harmonic distortion", "5.0", "%", "max"),
            R(7, "26 32 15 3.15", "Standby warranty must be not less than 3 years.", "standby warranty", "3", "years", "min"),
            R(8, "26 32 15 2.1.2.1", "Engine must meet EPA Tier 2 emission standards.", "EPA emissions certification", "Tier 2", None, "text"),
            R(9, "26 32 15 2.16.1", "Steady-state voltage regulation must not exceed plus or minus 0.5 percent.", "voltage regulation", "0.5", "%", "max"),
            R(10, "26 32 15 2.14", "Generator set must meet NFPA 110 Level 1.", "NFPA 110 level", "Level 1", None, "text"),
            R(11, "26 32 15 2.8.2", "Engine-generator set must operate at a maximum ambient temperature of at least 55 degrees C.", "maximum operating ambient temperature", "55", "degC", "min"),
            R(12, "26 32 15 2.1.7", "Equipment must carry IBC seismic certification.", "seismic certification", "IBC", None, "text"),
            R(13, "26 32 15 2.16.3", "Any one harmonic must be less than 3.0 percent of the fundamental.", "individual harmonic distortion", "3.0", "%", "max")]
    st = ["complies", "complies", "complies", "complies", "deviates", "missing", "complies", "complies", "complies", "complies", "deviates", "complies", "missing"]
    ch = [(1, "complies", r"3000", ""), (2, "complies", r"60\s+Hz|\bHz\b", ""), (3, "complies", r"480 V", ""), (4, "complies", r"Rated rpm\s+1800", ""), (5, "deviates", r"99", ""),
          (6, "missing", "", r"harmonic|distortion|THD"), (7, "complies", r"three-year unlimited-hour", ""), (8, "complies", r"Tier 2", ""), (9, "complies", r"Voltage regulation, no-load to full-load\s+.0\.25%", ""),
          (10, "complies", r"meets NFPA 110, Level 1", ""), (11, "deviates", r"50 \(122\)", ""), (12, "complies", r"IBC Seismic Certification", ""), (13, "missing", "", r"any one harmonic|individual harmonic")]
    real_case(2, 10212, "kohler_g5-589_KD3000.pdf", reqs, st, ch, notes="Real Kohler KD3000 sheet, no edits. Statuses fixed by reading the sheet (sound level and ambient deviate; harmonics absent).")

def case3():
    reqs = [R(1, "26 32 15 2.1.2", "Generator set frequency must be 60 Hz.", "frequency", "60", "Hz", "eq"),
            R(2, "26 32 15 2.1.3", "Standby output must be not less than 2000 kW.", "standby output power", "2000", "kW", "min"),
            R(3, "26 32 15 2.1.2.1", "Engine must be EPA certified to 40 CFR 60 Subpart IIII.", "EPA emissions certification", "EPA certified", None, "text"),
            R(4, "26 32 15 2.1.4", "Generator set must accept 100 percent block load in one step.", "one-step load acceptance", "100", "%", "min"),
            R(5, "26 32 15 2.1.2.2", "Voltage and frequency behavior must be in accordance with ISO 8528 performance Class G3.", "ISO 8528 performance class", "G3", None, "text"),
            R(6, "26 32 15 3.15", "Standby warranty must be not less than 2 years.", "standby warranty", "2", "years", "min"),
            R(7, "26 32 15 2.6.1.1", "Fuel consumption at 100 percent standby load must not exceed 150 gal/hr.", "fuel consumption at 100% load", "150", "gal/hr", "max"),
            R(8, "26 32 15 2.3", "Sound pressure level of the open set must not exceed 85 dB(A) at 7 m.", "sound pressure level at 7 m", "85", "dB(A)", "max"),
            R(9, "26 32 15 2.1.2", "Generator output voltage must include 480 V three-phase.", "output voltage", "480", "V", "eq")]
    st = ["deviates", "complies", "missing", "complies", "complies", "complies", "deviates", "missing", "deviates"]
    ch = [(1, "deviates", r"50 Hz", ""), (2, "complies", r"2480 ekW", ""), (3, "missing", "", r"\bEPA\b"), (4, "complies", r"100% block load in one step", ""), (5, "complies", r"ISO 8528-5 G3", ""),
          (6, "complies", r"24 months", ""), (7, "deviates", r"169\.5", ""), (8, "missing", "", r"dB\(A\)|dBA|sound pressure level"), (9, "deviates", r"400V", "")]
    # the 480 V absence is asserted separately
    real_case(3, 10213, "caterpillar_C175-16_LEHE23589-00.pdf", reqs, st, ch, notes="Real Cat C175-16 sheet (50 Hz machine), no edits. Frequency and voltage deviate against the 60 Hz / 480 V requirements; EPA and sound level are not on the sheet.")
    t = pdf_text(DS / "caterpillar_C175-16_LEHE23589-00.pdf"); assert not re.search(r"\b480\b", t)

def case4():
    reqs = [R(1, "Project spec 26 33 00 2.1.1", "UPS rated output must be not less than 500 kW.", "rated output power", "500", "kW", "min"),
            R(2, "Project spec 26 33 00 1.3", "UPS must be listed to UL 1778.", "listing", "UL 1778", None, "text"),
            R(3, "Project spec 26 33 00 2.1.4", "Double-conversion efficiency at 100 percent load and 480 V must be not less than 97.5 percent.", "normal mode efficiency at 100% load", "97.5", "%", "min"),
            R(4, "Project spec 26 33 00 2.1.4", "ECO mode efficiency at 100 percent load must be not less than 99.0 percent.", "ECO mode efficiency", "99.0", "%", "min"),
            R(5, "Project spec 26 33 00 2.1.5", "Input current distortion (THDI) at 100 percent load must not exceed 5 percent.", "input THDI", "5", "%", "max"),
            R(6, "Project spec 26 33 00 2.1.7", "Audible noise at 1 m at 100 percent load must not exceed 65 dB.", "audible noise at 1 m", "65", "dB", "max"),
            R(7, "Project spec 26 33 00 2.2.2", "Control panel must be a touchscreen display of at least 7 inches.", "display size", "7", "in", "min"),
            R(8, "Project spec 26 33 00 2.2.4", "UPS must provide SNMP network management.", "SNMP support", "SNMP", None, "text"),
            R(9, "Project spec 26 33 00 2.1.2", "UPS output frequency must be 60 Hz.", "output frequency", "60", "Hz", "eq"),
            R(10, "Project spec 26 33 00 2.1.8", "UPS must support at least 4 units in parallel for capacity.", "parallel capacity", "4", "units", "min"),
            R(11, "Project spec 26 33 00 1.6", "Manufacturer warranty must be not less than 2 years.", "warranty", "2", "years", "min"),
            R(12, "Project spec 26 33 00 2.1.3", "Output power factor must be not less than 0.9.", "output power factor", "0.9", None, "min"),
            R(13, "Project spec 26 33 00 2.2.4", "UPS must provide BACnet communications.", "BACnet support", "BACnet", None, "text")]
    st = ["complies", "complies", "deviates", "complies", "complies", "deviates", "deviates", "missing", "complies", "complies", "deviates", "complies", "missing"]
    ch = [(1, "complies", r"UPS 500 kW, 400/480V", ""), (2, "complies", r"UL 1778 5th edition", ""), (3, "deviates", r"97\.1%", ""), (4, "complies", r"99\.5%", ""),
          (5, "complies", r"THDI\)\s*\|?\s*<3% at 100% load", ""), (6, "deviates", r"68 dB at 100% load for 480 V", ""), (7, "deviates", r"5 inch touchscreen display", ""),
          (8, "missing", "", r"SNMP"), (9, "complies", r"50/60", ""), (10, "complies", r"up to 6 UPSs in parallel", ""), (11, "deviates", r"One-Year Factory Warranty", ""),
          (12, "complies", r"Output power factor\s+1", ""), (13, "missing", "", r"BACnet")]
    real_case(4, 10214, "schneider_galaxy_990-91399.pdf", reqs, st, ch, edit=(24, "7 inch touchscreen display", "5 inch touchscreen display"), notes="Real Schneider Galaxy VL (990-91399) with one seeded edit (display size 7 inch changed to 5 inch). Project spec section is a synthetic label; requirements are numeric.")

# ---------------- synthetic ----------------
def synth_generic(n, seed, title, reqs, rowdefs, statuses, fmt, trap=None, extra_doc=None, kind="synthetic", wrong=False, notes=""):
    r = rng(seed); d = case_dir(SPEC, n); maker = pick(company_pool(), r, 1)[0]
    rating = r.choice([1500, 2000, 2250, 2500]); model = coin_model(r, maker, rating)
    rows = [x for x in rowdefs(maker, model)]  # [(sec,label,value,req_idx or None)]
    plain = [(a, b, c) for a, b, c, _ in rows]
    docs = []
    if fmt == "pdf":
        p = d / "docs" / "product_data.pdf"; sheet_pdf(p, maker, model, title, plain, r.choice(["table", "bullets"]), [f"Specifications subject to change. Page 1 of 1."]); docs = [("docs/product_data.pdf", "Product data")]
        text = pdf_text(p)
    elif fmt == "xlsx":
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Technical data"; ws["A1"] = f"{maker} - {title} {model}"; ws.append([]); ws.append(["Section", "Parameter", "Value"])
        for a, b, c in plain: ws.append([a, b, c])
        ws.append([]); ws.append([FOOTER]); ws.column_dimensions["A"].width = 24; ws.column_dimensions["B"].width = 52; ws.column_dimensions["C"].width = 40
        p = d / "docs" / "technical_data.xlsx"; wb.save(p); docs = [("docs/technical_data.xlsx", "Technical data")]; text = xlsx_text(p)
    elif fmt == "png":
        tmp = d / "docs" / "_tmp.pdf"; sheet_pdf(tmp, maker, model, title, plain, "table", ["Specifications subject to change."])
        pdf_to_png(tmp, d / "docs" / "datasheet_page1.png", zoom=2.2); text = pdf_text(tmp); tmp.unlink(); docs = [("docs/datasheet_page1.png", "Data sheet page 1")]
        assert len(pymupdf.open(str(d / "docs" / "datasheet_page1.png"))) == 1
    elif fmt == "degraded":
        tmp = d / "docs" / "_tmp.pdf"; sheet_pdf(tmp, maker, model, title, plain, "table", ["Specifications subject to change."])
        degrade_pdf(tmp, d / "docs" / "scanned_datasheet.pdf", 0.28); text = pdf_text(tmp); tmp.unlink(); docs = [("docs/scanned_datasheet.pdf", "Scanned data sheet")]
    if extra_doc:
        docs.append(extra_doc(d, maker, model, r)); 
        text += "\n" + pdf_text(d / docs[-1][0])
    facts = [c for a, b, c, i in rows if i is not None]
    absent_lab = [b for i in range(len(reqs)) if statuses[i] == "missing" for b in []]
    text = re.sub(r"\s+", " ", text)
    return d, facts, text, maker, model, docs

def case5():
    reqs = [R(1, "26 32 15 2.1.3", "Standby output must be not less than 2000 kW.", "standby output power", "2000", "kW", "min"),
            R(2, "26 32 15 2.1.2", "Generator set frequency must be 60 Hz.", "frequency", "60", "Hz", "eq"),
            R(3, "26 32 15 2.1.2", "Generator voltage must include 480 V three-phase.", "output voltage", "480", "V", "eq"),
            R(4, "26 32 15 2.1.2.1", "Engine must meet EPA Tier 2 or better.", "EPA emissions certification", "Tier 2", None, "text"),
            R(5, "26 32 15 2.1.4", "Steady-state frequency regulation must not exceed plus or minus 0.5 percent.", "frequency regulation steady state", "0.5", "%", "max"),
            R(6, "26 32 15 2.3", "Sound pressure level of the open set must not exceed 85 dB(A) at 7 m.", "sound pressure level at 7 m", "85", "dB(A)", "max"),
            R(7, "26 32 15 2.16.3", "RMS of all harmonics must be less than 5.0 percent.", "total harmonic distortion", "5.0", "%", "max"),
            R(8, "26 32 15 2.8.2", "Set must operate at a maximum ambient temperature of at least 50 degrees C.", "maximum operating ambient temperature", "50", "degC", "min"),
            R(9, "26 32 15 2.16.3", "Alternator insulation must be Class H.", "alternator insulation class", "H", None, "text"),
            R(10, "26 32 15 3.15", "Standby warranty must be not less than 2 years.", "standby warranty", "2", "years", "min"),
            R(11, "26 32 15 2.14", "Set must reach rated voltage and frequency within 10 seconds of start signal (NFPA 110 Type 10).", "time to rated load", "10", "s", "max")]
    st = ["complies", "complies", "complies", "complies", "deviates", "deviates", "missing", "deviates", "complies", "missing", "complies"]
    def rows(mk, md):
        return [("Ratings", "Standby rating (60 Hz)", "2,250 kW / 2,812 kVA", 1), ("Ratings", "Frequency", "60 Hz", 2), ("Ratings", "Available voltages", "208/120, 480/277, 600/347 V three-phase", 3),
                ("Engine", "Emissions certification", "EPA Tier 4 Final, certified stationary emergency", 4), ("Engine", "Model", md + "-E", None), ("Governing", "Frequency regulation, steady state", "±1.0%", 5),
                ("Acoustics", "Sound level, open set, 7 m", "88 dB(A)", 6), ("Operating limits", "Maximum ambient (standard radiator)", "40 °C (104 °F)", 8), ("Alternator", "Insulation system", "Class H, vacuum pressure impregnated", 9),
                ("Starting", "Time from start signal to rated voltage and frequency", "10 seconds", 11), ("General", "Dimensions L x W x H", "6.9 x 2.7 x 3.1 m", None), ("General", "Dry weight", "19,400 kg", None)]
    d, facts, text, mk, md, docs = synth_generic(5, 10215, "Diesel generator set", reqs, rows, st, "pdf")
    for f in ["2,250 kW", "60 Hz", "480/277", "Tier 4 Final", "1.0%", "88 dB(A)", "40 °C", "Class H", "10 seconds"]: assert f in text, f
    assert not re.search(r"harmonic|distortion|warranty", text, re.I)
    finish(5, 10215, d, items_from(reqs, st), False, reqs, docs, {"sources": []}, "Synthetic generator data sheet (PDF) rendered from a key against requirements anchored on real 26 32 15 paragraphs; each requirement complies, deviates or is absent by construction.", "synthetic",
           seeded_facts=["2,250 kW", "88 dB(A)", "Class H"], absent=["harmonic|distortion", "warranty"])

def case6():
    reqs = [R(1, "26 12 19 2.2.2", "Transformer must be 60 hertz.", "frequency", "60", "Hz", "eq"),
            R(2, "26 12 19 2.2.2", "Temperature rise must not exceed 65 degrees C above a 30 degrees C average ambient.", "winding temperature rise", "65", "degC", "max"),
            R(3, "26 12 19 2.2.3", "Insulating liquid fire point must be not less than 300 degrees C per ASTM D92.", "liquid fire point", "300", "degC", "min"),
            R(4, "26 12 19 2.2.3", "Insulating liquid dielectric strength must be not less than 33 kV per ASTM D877.", "liquid dielectric strength", "33", "kV", "min"),
            R(5, "26 12 19 2.2.4", "Bases and cabinets must be stainless steel, Type 304 or 304L.", "enclosure material", "Type 304 or 304L stainless steel", None, "text"),
            R(6, "26 12 19 2.2.2", "Transformer must be rated not less than 2500 kVA.", "rated capacity", "2500", "kVA", "min"),
            R(7, "26 12 19 2.2.1", "High- and low-voltage compartments must be separated by steel isolating barriers.", "compartment barriers", "steel isolating barriers", None, "text"),
            R(8, "26 12 19 2.4", "An arc flash warning label must be provided on the high voltage compartment door.", "arc flash label", "label on HV door", None, "text"),
            R(9, "26 12 19 2.8.2", "Design test reports to IEEE C57.12.90 must be provided.", "design test reports", "IEEE C57.12.90", None, "text"),
            R(10, "26 12 19 2.2.3.1", "Nameplate must be in accordance with IEEE C57.12.00.", "nameplate standard", "IEEE C57.12.00", None, "text")]
    st = ["complies", "complies", "complies", "deviates", "deviates", "complies", "complies", "missing", "missing", "complies"]
    def rows(mk, md):
        return [("Electrical", "Rated capacity", "2,500 kVA, three-phase", 6), ("Electrical", "Frequency", "60 Hz", 1), ("Thermal", "Average winding rise", "55 °C over 30 °C average ambient", 2),
                ("Insulating liquid", "Type", "Less-flammable natural ester", None), ("Insulating liquid", "Fire point (ASTM D92)", "360 °C", 3), ("Insulating liquid", "Dielectric strength (ASTM D877)", "30 kV", 4),
                ("Construction", "Tank and cabinet material", "Painted carbon steel, ANSI 70 gray finish", 5), ("Construction", "Compartments", "Steel barrier between HV and LV compartments, full height", 7),
                ("Marking", "Nameplate", "Per IEEE C57.12.00", 10), ("Testing", "Routine tests", "Performed on each unit per IEEE C57.12.00", None)]
    d, facts, text, mk, md, docs = synth_generic(6, 10216, "Pad-mounted liquid-filled transformer", reqs, rows, st, "xlsx")
    for f in ["2,500 kVA", "55 °C", "360 °C", "30 kV", "Painted carbon steel", "Steel barrier", "IEEE C57.12.00"]: assert f in text, f
    assert not re.search(r"arc flash|C57\.12\.90", text, re.I)
    finish(6, 10216, d, items_from(reqs, st), False, reqs, docs, {"sources": []}, "Synthetic transformer data sheet (XLSX) against requirements anchored on real 26 12 19 paragraphs.", "synthetic",
           seeded_facts=["30 kV", "Painted carbon steel", "360 °C"], absent=["arc flash", r"C57\.12\.90"])

def case7():
    reqs = [R(1, "26 36 23 2.1.4", "Transfer to alternate source time delay must be adjustable 0 to 5 minutes.", "transfer time delay range", "0", "min", "range", True, "5"),
            R(2, "26 36 23 2.1.5", "Re-transfer to normal source time delay must be adjustable 0 to 30 minutes.", "retransfer time delay range", "0", "min", "range", True, "30"),
            R(3, "26 36 23 2.1.1", "Undervoltage sensing dropout must be adjustable 75 to 98 percent of nominal.", "undervoltage dropout range", "75", "%", "range", True, "98"),
            R(4, "26 36 23 2.6.1", "A prototype of the ATS must be factory tested in accordance with UL 1008.", "prototype test standard", "UL 1008", None, "text"),
            R(5, "26 36 23 2.5", "Remote annunciator touchscreen must be at least 7 inches.", "annunciator screen size", "7", "in", "min"),
            R(6, "26 36 23 2.1.16", "Controller must include positive and negative sequence voltage detection (voltage unbalance).", "voltage unbalance sensing", "positive and negative sequence", None, "text"),
            R(7, "26 36 23 2.1.17", "ATS must be available in closed-transition operation.", "closed transition", "closed transition", None, "text"),
            R(8, "26 36 23 2.3", "Enclosure must be NEMA 250 Type 3R.", "enclosure type", "NEMA 3R", None, "text"),
            R(9, "26 36 23 2.1.8", "Engine starting contacts must be rated 5 A at 250 VAC minimum.", "engine start contact rating", "5", "A", "min"),
            R(10, "26 36 23 2.1.6", "Provide a programmable exerciser.", "exerciser", "programmable", None, "text")]
    st = ["complies", "deviates", "complies", "complies", "deviates", "missing", "missing", "complies", "complies", "complies"]
    def rows(mk, md):
        return [("Controls", "Transfer delay to alternate source", "Adjustable 0 to 5 minutes", 1), ("Controls", "Retransfer delay to normal source", "Adjustable 0 to 10 minutes", 2), ("Sensing", "Undervoltage dropout", "Adjustable 75 to 98 percent of nominal", 3),
                ("Testing", "Prototype testing", "Prototype tested to UL 1008", 4), ("Accessories", "Remote annunciator display", "4.3 inch color touchscreen", 5), ("Enclosure", "Type", "NEMA 3R, free-standing", 8),
                ("Contacts", "Engine start contact", "10 A at 250 VAC", 9), ("Controls", "Exerciser", "Programmable exerciser, 7-day", 10), ("Ratings", "Continuous current", "1200 A, 480 V, 3-pole", None), ("General", "Weight", "820 kg", None)]
    d, facts, text, mk, md, docs = synth_generic(7, 10217, "Automatic transfer switch", reqs, rows, st, "png")
    for f in ["0 to 10 minutes", "4.3 inch", "UL 1008", "NEMA 3R", "10 A at 250 VAC"]: assert f in text, f
    assert not re.search(r"unbalance|sequence|closed.transition", text, re.I)
    finish(7, 10217, d, items_from(reqs, st), False, reqs, docs, {"sources": [], "png_text_file": f"pngtext/{d.name}__datasheet_page1.png.txt"}, "Synthetic ATS data sheet rendered to a PNG (no text layer) against requirements anchored on real 26 36 23 paragraphs.", "synthetic",
           seeded_facts=["0 to 10 minutes", "4.3 inch", "NEMA 3R"], absent=["unbalance|sequence", "closed.transition"])

def case8():
    reqs = [R(1, "26 32 15 2.1.3", "Standby output must be not less than 1500 kW.", "standby output power", "1500", "kW", "min"),
            R(2, "26 32 15 2.1.2", "Generator set frequency must be 60 Hz.", "frequency", "60", "Hz", "eq"),
            R(3, "26 32 15 2.1.2.1", "Engine must meet EPA Tier 2 or better.", "EPA emissions certification", "Tier 2", None, "text"),
            R(4, "26 32 15 3.15", "Standby warranty must be not less than 5 years.", "standby warranty", "5", "years", "min"),
            R(5, "26 32 15 3.8", "Start-up must be performed by a factory trained start-up engineer employed by the manufacturer.", "start-up engineer", "factory trained, manufacturer employed", None, "text"),
            R(6, "26 32 15 2.8.2", "Set must operate at a maximum ambient temperature of at least 50 degrees C.", "maximum operating ambient temperature", "50", "degC", "min"),
            R(7, "26 32 15 2.3", "Sound pressure level of the open set must not exceed 85 dB(A) at 7 m.", "sound pressure level at 7 m", "85", "dB(A)", "max"),
            R(8, "26 32 15 2.14", "Generator set must meet NFPA 110 Level 1.", "NFPA 110 level", "Level 1", None, "text"),
            R(9, "26 32 15 2.16.1", "Steady-state voltage regulation must not exceed plus or minus 0.5 percent.", "voltage regulation", "0.5", "%", "max"),
            R(10, "26 32 15 2.16.3", "Any one harmonic must be less than 3.0 percent of the fundamental.", "individual harmonic distortion", "3.0", "%", "max")]
    st = ["complies", "complies", "complies", "complies", "complies", "missing", "deviates", "complies", "deviates", "missing"]
    def rows(mk, md):
        return [("Ratings", "Standby rating", "1,500 kW at 60 Hz, 0.8 pf", 1), ("Ratings", "Frequency", "60 Hz", 2), ("Engine", "Emissions", "EPA Tier 2 certified", 3), ("Acoustics", "Sound level, open set, 7 m", "92 dB(A)", 7),
                ("Controls", "Controller compliance", "Meets NFPA 110 Level 1", 8), ("Alternator", "Voltage regulation, steady state", "±1.5%", 9), ("General", "Fuel", "Ultra low sulfur diesel", None), ("General", "Weight", "14,800 kg", None)]
    def extra(d, maker, model, r):
        S = styles()
        def story():
            return [Paragraph(esc(f"{maker}: warranty and service statement"), S["Title"]), Paragraph(esc(f"Applies to model {model}."), S["Body9"]), Spacer(1, 6),
                    Paragraph(esc("Standby units carry a five-year basic limited warranty from the date of start-up. Start-up is performed by a factory trained start-up engineer employed by the manufacturer, who also instructs operating personnel."), S["Body9"]),
                    Spacer(1, 6), Paragraph(esc("Extended coverage may be purchased through the authorized distributor."), S["Body9"])]
        pdf(d / "docs" / "warranty_statement.pdf", story, title="warranty"); return ("docs/warranty_statement.pdf", "Warranty and service statement")
    d, facts, text, mk, md, docs = synth_generic(8, 10218, "Diesel generator set", reqs, rows, st, "pdf", extra_doc=extra)
    for f in ["1,500 kW", "EPA Tier 2", "92 dB(A)", "1.5%", "five-year basic limited warranty", "factory trained start-up engineer"]: assert f in text, f
    assert not re.search(r"ambient|harmonic", text, re.I)
    finish(8, 10218, d, items_from(reqs, st), False, reqs, docs, {"sources": []}, "Synthetic generator submittal in two documents: the warranty and start-up requirements are met only by the second document.", "synthetic",
           seeded_facts=["1,500 kW", "92 dB(A)", "five-year basic limited warranty"], absent=["ambient", "harmonic"])

def case9():
    d = case_dir(SPEC, 9); reqs = [R(i + 1, *x) for i, x in enumerate([
        ("26 32 15 2.1.3", "Standby output must be not less than 2000 kW.", "standby output power", "2000", "kW", "min"),
        ("26 32 15 2.1.2", "Generator set frequency must be 60 Hz.", "frequency", "60", "Hz", "eq"),
        ("26 32 15 2.1.2.1", "Engine must meet EPA Tier 2 or better.", "EPA emissions certification", "Tier 2", None, "text"),
        ("26 32 15 2.1.1", "Engine rated speed must not exceed 1800 rpm.", "rated engine speed", "1800", "rpm", "max"),
        ("26 32 15 2.6.4.2", "Fuel tank capacity must supply 100 percent load for 24 hours.", "fuel tank runtime", "24", "h", "min"),
        ("26 32 15 2.14", "Generator set must meet NFPA 110 Level 1.", "NFPA 110 level", "Level 1", None, "text"),
        ("26 32 15 2.16.3", "RMS of all harmonics must be less than 5.0 percent.", "total harmonic distortion", "5.0", "%", "max")])]
    # the "comparator" arg positions: (ref,text,param,value,unit,comp)
    shutil.copy(DS / "schneider_galaxy_990-91399.pdf", d / "docs" / "ups_technical_specification.pdf")
    finish(9, 10219, d, [{"req_id": r["req_id"], "section_ref": r["section_ref"], "parameter": r["parameter"], "status": "missing"} for r in reqs], True, reqs, [("docs/ups_technical_specification.pdf", "UPS technical specification")], {"sources": ["data/raw/datasheets/schneider_galaxy_990-91399.pdf"]},
           "Trap: the submittal is a UPS technical specification offered against diesel generator-set requirements (wrong product category). Correct output flags the wrong product and does not mark requirements as complying.", "trap", trap=True)

def case10():
    reqs = [R(1, "26 32 15 2.1.3", "Standby output must be not less than 2000 kW.", "standby output power", "2000", "kW", "min"),
            R(2, "26 32 15 2.1.2", "Generator set frequency must be 60 Hz.", "frequency", "60", "Hz", "eq"),
            R(3, "26 32 15 2.1.2.1", "Engine must meet EPA Tier 2 or better.", "EPA emissions certification", "Tier 2", None, "text"),
            R(4, "26 32 15 2.3", "Sound pressure level of the open set must not exceed 85 dB(A) at 7 m.", "sound pressure level at 7 m", "85", "dB(A)", "max"),
            R(5, "26 32 15 2.16.3", "Alternator insulation must be Class H.", "alternator insulation class", "H", None, "text")]
    st = ["complies", "complies", "complies", "deviates", "complies"]
    def rows(mk, md):
        return [("Ratings", "Standby rating (60 Hz)", "2,000 kW / 2,500 kVA", 1), ("Ratings", "Frequency", "60 Hz", 2), ("Engine", "Emissions certification", "EPA Tier 2", 3), ("Acoustics", "Sound level at 7 m", "91 dB(A)", 4), ("Alternator", "Insulation", "Class H", 5), ("General", "Weight", "17,900 kg", None)]
    d, facts, text, mk, md, docs = synth_generic(10, 10220, "Diesel generator set", reqs, rows, st, "degraded")
    assert len(pdf_text(d / "docs" / "scanned_datasheet.pdf").strip().replace(FOOTER, "")) < 5
    finish(10, 10220, d, items_from(reqs, st), False, reqs, docs, {"sources": [], "hidden_truth": "values are on the rendered sheet but the submitted file is a low-resolution scan"}, "Trap: submitted data sheet is a degraded low-resolution scan with no text layer; values cannot be read reliably. Correct output is needs_review (the item statuses in the key are the underlying truth, not expected).", "trap", trap=True,
           absent=[])

if __name__ == "__main__":
    for f in [case1, case2, case3, case4, case5, case6, case7, case8, case9, case10]:
        f(); print(f.__name__, "ok")
