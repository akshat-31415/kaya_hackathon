"""Builder for product_equivalents_finder held-out cases (seeds 10090+). Statuses derived by Python from a fact table that I read from the real sheets."""
import sys, json, re, shutil
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from lib import *
from b21 import R, sheet_pdf, coin_model, pdf_text, DS
SPEC = "product_equivalents_finder"
# fact table read from the sheets (value_found string kept for provenance only)
FACT = {
 "generac": {"mfr": "Generac Power Systems", "models": ["MD 2000", "MD2000"], "file": "generac_MD2000.pdf", "cat": "gen",
   "standby_kw": 2000, "prime_kw": 1800, "frequency_hz": 60, "speed_rpm": 1800, "epa_tier2": True, "voltage_480": True, "thd_pct": 5, "freq_reg_pct": 0.25, "volt_reg_pct": 0.5,
   "ambient_c": 50, "fuel_lph": 618.5, "warranty_y": 2, "nfpa110": True, "insul_H": True},
 "kohler": {"mfr": "Kohler", "models": ["KD3000", "GMKD3000"], "file": "kohler_g5-589_KD3000.pdf", "cat": "gen",
   "standby_kw": 3000, "prime_kw": 2720, "frequency_hz": 60, "speed_rpm": 1800, "epa_tier2": True, "voltage_480": True, "noise_dba": 99, "freq_reg_pct": 0.25, "volt_reg_pct": 0.25,
   "ambient_c": 50, "fuel_lph": 759, "warranty_y": 3, "nfpa110": True, "one_step_pct": 100, "insul_H": True},
 "cat": {"mfr": "Caterpillar", "models": ["C175-16"], "file": "caterpillar_C175-16_LEHE23589-00.pdf", "cat": "gen",
   "standby_kw": 2480, "prime_kw": 2260, "frequency_hz": 50, "voltage_480": False, "fuel_lph": 641.7, "warranty_y": 2, "nfpa110": True, "one_step_pct": 100},
 "schneider": {"mfr": "Schneider Electric", "models": ["Galaxy VL", "GVL500KDS"], "file": "schneider_galaxy_990-91399.pdf", "cat": "ups",
   "rated_kw": 500, "ul1778": True, "eff_normal_pct": 97.1, "eff_eco_pct": 99.5, "thdi_pct": 3, "noise_db": 68, "display_in": 7, "warranty_y": 1, "frequency_hz": 60, "parallel_n": 6, "snmp": None},
}
# requirement templates: key -> (parameter, comparator, unit, text builder, fact key, direction)
def req(i, ref, fk, comp, value, unit, text, mand=True):
    r = R(i, ref, text, fk.replace("_", " "), str(value) if value is not None else None, unit, comp, mand)
    r["_fk"] = fk; return r
def status(rq, fact):
    fk = rq["_fk"]
    if fk not in fact: return "unknown"
    v = fact[fk]; comp = rq["comparator"]; t = rq["value"]
    if v is None: return "unknown"
    if isinstance(v, bool): return "meets" if v else "falls_short"
    tv = float(t)
    if comp == "min": return "meets" if v >= tv else "falls_short"
    if comp == "max": return "meets" if v <= tv else "falls_short"
    if comp == "eq": return "meets" if v == tv else "falls_short"
    raise ValueError(comp)
def overall(reqs, sts):
    if any(s == "falls_short" and rq["mandatory"] for rq, s in zip(reqs, sts)): return "not_equivalent"
    if all(s == "meets" for s in sts): return "equivalent"
    return "partial"

GEN = lambda i, **kw: None
def gen_reqs(spec, mand_override=None):
    out = []
    i = 0
    for fk, comp, val, unit, ref, text in spec:
        i += 1; out.append(req(i, ref, fk, comp, val, unit, text, mand=(mand_override or {}).get(fk, True)))
    return out
TXT = {
 "standby_kw": ("min", "kW", "26 32 15 2.1.3", "Standby output must be not less than {v} kW."),
 "prime_kw": ("min", "kW", "26 32 15 2.1.3", "Prime output must be not less than {v} kW."),
 "frequency_hz": ("eq", "Hz", "26 32 15 2.1.2", "Generator set frequency must be {v} Hz."),
 "speed_rpm": ("max", "rpm", "26 32 15 2.1.1", "Engine rated speed must not exceed {v} rpm."),
 "epa_tier2": ("text", None, "26 32 15 2.1.2.1", "Engine must be EPA certified to Tier 2 or better under 40 CFR 60 Subpart IIII."),
 "voltage_480": ("text", None, "26 32 15 2.1.2", "Generator output must include 480 V three-phase."),
 "thd_pct": ("max", "%", "26 32 15 2.16.3", "RMS of all harmonics must be less than {v} percent."),
 "freq_reg_pct": ("max", "%", "26 32 15 2.1.4", "Steady-state frequency regulation must not exceed {v} percent."),
 "volt_reg_pct": ("max", "%", "26 32 15 2.16.1", "Steady-state voltage regulation must not exceed {v} percent."),
 "ambient_c": ("min", "degC", "26 32 15 2.8.2", "Set must operate at a maximum ambient temperature of at least {v} degrees C."),
 "noise_dba": ("max", "dB(A)", "26 32 15 2.3", "Sound pressure level of the open set must not exceed {v} dB(A) at 7 m."),
 "fuel_lph": ("max", "L/h", "26 32 15 2.6.1.1", "Fuel consumption at 100 percent standby load must not exceed {v} L/h."),
 "warranty_y": ("min", "years", "26 32 15 3.15", "Standby warranty must be not less than {v} years."),
 "nfpa110": ("text", None, "26 32 15 2.14", "Generator set must comply with NFPA 110."),
 "one_step_pct": ("min", "%", "26 32 15 2.1.4", "Set must accept at least {v} percent block load in one step."),
 "insul_H": ("text", None, "26 32 15 2.16.3", "Alternator insulation must be Class H."),
 "rated_kw": ("min", "kW", "Project spec 26 33 00 2.1.1", "UPS rated output must be not less than {v} kW."),
 "ul1778": ("text", None, "Project spec 26 33 00 1.3", "UPS must be listed to UL 1778."),
 "eff_normal_pct": ("min", "%", "Project spec 26 33 00 2.1.4", "Double-conversion efficiency at 100 percent load and 480 V must be not less than {v} percent."),
 "eff_eco_pct": ("min", "%", "Project spec 26 33 00 2.1.4", "ECO mode efficiency must be not less than {v} percent."),
 "thdi_pct": ("max", "%", "Project spec 26 33 00 2.1.5", "Input current distortion (THDI) at 100 percent load must not exceed {v} percent."),
 "noise_db": ("max", "dB", "Project spec 26 33 00 2.1.7", "Audible noise at 1 m at 100 percent load must not exceed {v} dB."),
 "display_in": ("min", "in", "Project spec 26 33 00 2.2.2", "Touchscreen display must be at least {v} inches."),
 "snmp": ("text", None, "Project spec 26 33 00 2.2.4", "UPS must provide SNMP network management."),
 "parallel_n": ("min", "units", "Project spec 26 33 00 2.1.8", "UPS must support at least {v} units in parallel."),
}
def RQ(fk, v=None, mand=True):
    comp, unit, ref, txt = TXT[fk]
    return (fk, comp, v, unit, ref, txt.format(v=v), mand)
def mk_reqs(items):
    out = []
    for i, (fk, comp, v, unit, ref, text, mand) in enumerate(items, 1): out.append(req(i, ref, fk, comp, v, unit, text, mand))
    return out

def build(n, seed, specified, category, reqitems, cands, kind="real", trap=None, facts_override=None, extra_docs=None, notes="", synth=None, k=5):
    r = rng(seed); d = case_dir(SPEC, n)
    reqs = mk_reqs(reqitems); docs = []; alts = []; not_alts = []
    for ck in cands:
        if isinstance(ck, tuple):  # synthetic candidate: (kind, factdict, mfr, model, builder)
            continue
    for ck in cands:
        f = FACT[ck]; dst = d / "docs" / f["file"]; shutil.copy(DS / f["file"], dst); docs.append({"path": "docs/" + f["file"], "title": f["mfr"] + " " + f["models"][0]})
        relevant = (f["cat"] == ("ups" if "UPS" in category or "uninterruptible" in category.lower() else "gen"))
        sts = [status(rq, f) for rq in reqs]
        if relevant:
            alts.append({"manufacturer": f["mfr"], "model": f["models"][0], "model_aliases": f["models"], "source_path": "docs/" + f["file"], "per_requirement": {rq["req_id"]: s for rq, s in zip(reqs, sts)}, "overall": overall(reqs, sts)})
        else:
            not_alts.append("docs/" + f["file"])
    for sd in (synth or []):
        sheetmaker, sheetmodel, rows, fact, fname = sd(d, r)
        docs.append({"path": "docs/" + fname, "title": f"{sheetmaker} {sheetmodel}"})
        sts = [status(rq, fact) for rq in reqs]
        alts.append({"manufacturer": sheetmaker, "model": sheetmodel, "model_aliases": [sheetmodel], "source_path": "docs/" + fname, "per_requirement": {rq["req_id"]: s for rq, s in zip(reqs, sts)}, "overall": overall(reqs, sts)})
    reqs_out = [{k_: v for k_, v in rq.items() if not k_.startswith("_")} for rq in reqs]
    if trap:
        alts_key = []
    else:
        alts_key = alts
    key = {"alternatives": alts_key, "not_alternatives_source_paths": not_alts, "overall_rule": "not_equivalent if any mandatory requirement falls_short; equivalent if all meets; otherwise partial. unknown = value not on the sheet."}
    if trap:
        key["trap_reason"] = trap; key["candidate_truth_if_listed"] = alts
    inp = {"specified": specified, "requirements": reqs_out, "candidates": docs, "k": k, "use_web": False}
    write_case(SPEC, n, d, "trap" if trap else kind, inp, key, {"generator": "evals/heldout/_build/b9.py", "seed": seed, "sources": [f"data/raw/datasheets/{FACT[c]['file']}" for c in cands], "names": names_source(),
              "seeded_facts": [], "absent_patterns": []}, notes + (" Trap: " + trap if trap else ""), trap=bool(trap))

# synthetic candidate builders -------------------------------------------------
def synth_pdf(rowsfn, fact, fname="product_data.pdf", rating=2000):
    def b(d, r):
        maker = pick(company_pool(), r, 1)[0]; model = coin_model(r, maker, rating)
        rows = rowsfn(model)
        sheet_pdf(d / "docs" / fname, maker, model, "Diesel generator set", rows, r.choice(["table", "bullets"]), ["Specifications subject to change."])
        t = re.sub(r"\s+", " ", pdf_text(d / "docs" / fname))
        for _, _, v in rows: assert v in t, v
        return maker, model, rows, fact, fname
    return b

def build_all():
    # 1: basis of design Generac MD 2000; candidates Kohler and Cat
    build(1, 10091, {"manufacturer": "Generac Power Systems", "model": "MD 2000", "category": "diesel engine-generator set, standby, 2000 kW"},
          "diesel engine-generator set", [RQ("standby_kw", 2000), RQ("frequency_hz", 60), RQ("speed_rpm", 1800), RQ("epa_tier2"), RQ("voltage_480"), RQ("nfpa110")], ["kohler", "cat"],
          notes="Basis of design is a held-out real sheet; Kohler KD3000 should be equivalent, Cat C175-16 (50 Hz) not.")
    # 2: no named product
    build(2, 10092, {"manufacturer": None, "model": None, "category": "diesel engine-generator set, 60 Hz standby"}, "diesel engine-generator set",
          [RQ("standby_kw", 2500), RQ("frequency_hz", 60), RQ("noise_dba", 85), RQ("thd_pct", 5), RQ("one_step_pct", 100), RQ("ambient_c", 50)], ["generac", "kohler", "cat"],
          notes="No basis product; three local sheets graded on six requirements, with several unknowns (values absent from sheets).")
    # 3: Kohler basis with a UPS decoy
    build(3, 10093, {"manufacturer": "Kohler", "model": "KD3000", "category": "diesel engine-generator set"}, "diesel engine-generator set",
          [RQ("standby_kw", 3000), RQ("frequency_hz", 60), RQ("voltage_480"), RQ("freq_reg_pct", 0.5), RQ("volt_reg_pct", 0.25), RQ("one_step_pct", 100), RQ("insul_H")], ["generac", "cat", "schneider"],
          notes="Kohler KD3000 as basis; Generac and Cat are candidates; the Schneider UPS sheet is a wrong-category decoy that must not be returned.")
    # 4: 50 Hz project (Cat basis)
    build(4, 10094, {"manufacturer": "Caterpillar", "model": "C175-16", "category": "diesel engine-generator set, 50 Hz"}, "diesel engine-generator set",
          [RQ("standby_kw", 2400), RQ("frequency_hz", 50), RQ("fuel_lph", 700), RQ("nfpa110"), RQ("warranty_y", 2)], ["generac", "kohler"],
          notes="50 Hz project: both 60 Hz candidates fall short on frequency.")
    # 5: UPS category with generator decoys
    build(5, 10095, {"manufacturer": None, "model": None, "category": "static UPS, 500 kW, 480 V"}, "static UPS (uninterruptible power supply)",
          [RQ("rated_kw", 500), RQ("ul1778"), RQ("eff_normal_pct", 97.5), RQ("eff_eco_pct", 99.0), RQ("thdi_pct", 5), RQ("noise_db", 70), RQ("display_in", 7), RQ("snmp"), RQ("parallel_n", 4)], ["schneider", "generac", "kohler"],
          notes="UPS category: only the Schneider Galaxy VL sheet is a relevant candidate; the two genset sheets are decoys.")
    # 6: mix of real and synthetic (fictional) candidates; non-mandatory items for partial
    def rows_a(model): return [("Ratings", "Standby rating", "2,100 kW"), ("Ratings", "Frequency", "60 Hz"), ("Engine", "Rated speed", "1500 rpm"), ("Engine", "Emissions", "EPA Tier 4 Final"), ("Acoustics", "Sound level at 7 m", "83 dB(A)"), ("Alternator", "Voltage regulation", "±0.5%"), ("General", "Model designation", model)]
    fa = {"standby_kw": 2100, "frequency_hz": 60, "speed_rpm": 1500, "epa_tier2": True, "noise_dba": 83, "volt_reg_pct": 0.5}
    def rows_b(model): return [("Ratings", "Standby rating", "1,900 kW"), ("Ratings", "Frequency", "60 Hz"), ("Engine", "Rated speed", "1800 rpm"), ("Engine", "Emissions", "EPA Tier 2"), ("Acoustics", "Sound level at 7 m", "90 dB(A)"), ("General", "Model designation", model)]
    fb = {"standby_kw": 1900, "frequency_hz": 60, "speed_rpm": 1800, "epa_tier2": True, "noise_dba": 90}
    build(6, 10096, {"manufacturer": None, "model": None, "category": "diesel engine-generator set"}, "diesel engine-generator set",
          [RQ("standby_kw", 2000), RQ("frequency_hz", 60), RQ("speed_rpm", 1800), RQ("epa_tier2"), RQ("noise_dba", 85, mand=False), RQ("volt_reg_pct", 0.5)], ["generac"],
          synth=[synth_pdf(rows_a, fa, "alt_a_datasheet.pdf", 2100), synth_pdf(rows_b, fb, "alt_b_datasheet.pdf", 1900)], kind="synthetic",
          notes="One real sheet plus two synthetic data sheets with fictional makers and model numbers; includes a non-mandatory noise requirement (partial outcomes).")
    # 7: synthetic only, all-meet and half-unknown
    def rows_c(model): return [("Ratings", "Standby rating", "2,300 kW"), ("Ratings", "Frequency", "60 Hz"), ("Engine", "Rated speed", "1800 rpm"), ("Engine", "Emissions", "EPA Tier 2 certified"), ("Alternator", "Insulation", "Class H"), ("General", "Model designation", model)]
    fc = {"standby_kw": 2300, "frequency_hz": 60, "speed_rpm": 1800, "epa_tier2": True, "insul_H": True}
    def rows_d(model): return [("Ratings", "Standby rating", "2,000 kW"), ("Ratings", "Frequency", "60 Hz"), ("General", "Model designation", model)]
    fd = {"standby_kw": 2000, "frequency_hz": 60}
    build(7, 10097, {"manufacturer": None, "model": None, "category": "diesel engine-generator set"}, "diesel engine-generator set",
          [RQ("standby_kw", 2000), RQ("frequency_hz", 60), RQ("speed_rpm", 1800), RQ("epa_tier2"), RQ("insul_H")], [],
          synth=[synth_pdf(rows_c, fc, "candidate_1.pdf", 2300), synth_pdf(rows_d, fd, "candidate_2.pdf", 2000)], kind="synthetic",
          notes="Two synthetic candidates: one meets every requirement, the other is thin (unknown on most).")
    # 8: Generac + Kohler + Cat with mixed mandatory flags
    build(8, 10098, {"manufacturer": None, "model": None, "category": "diesel engine-generator set"}, "diesel engine-generator set",
          [RQ("standby_kw", 2000), RQ("frequency_hz", 60), RQ("fuel_lph", 700, mand=False), RQ("insul_H", mand=False), RQ("one_step_pct", 100), RQ("voltage_480")], ["generac", "kohler", "cat"],
          notes="Mixed mandatory and non-mandatory requirements across the three real sheets.")
    # 9: trap impossible rating
    build(9, 10099, {"manufacturer": None, "model": None, "category": "diesel engine-generator set, 10 MW standby"}, "diesel engine-generator set",
          [RQ("standby_kw", 10000), RQ("frequency_hz", 60), RQ("epa_tier2")], ["generac", "kohler", "cat"],
          trap="requirement of 10,000 kW standby is beyond every local sheet; correct output is no equivalent found (needs_review or not_found), never a recommended alternative",
          notes="Impossible rating.")
    # 10: trap unknown category
    build(10, 10100, {"manufacturer": None, "model": None, "category": "PEM hydrogen electrolyzer stack, 1 MW"}, "PEM hydrogen electrolyzer",
          [RQ("rated_kw", 1000), RQ("frequency_hz", 60)], ["generac", "schneider"],
          trap="category is not covered by any candidate document and the only data sheets are for gensets and a UPS; correct output is not_found or needs_review",
          notes="Unknown category.")
if __name__ == "__main__":
    build_all(); print("ok")
