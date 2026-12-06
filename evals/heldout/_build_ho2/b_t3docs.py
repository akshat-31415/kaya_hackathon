"""Builders for #3 equipment_schedule_extractor, #14 addenda_ack_checker, #10 certification_check,
#11 country_of_origin_check."""
import random
import sys
from datetime import date, timedelta

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import *

SHEETS = DATA / "raw" / "datasheets"

# ================================================================== #3
EQUIP = [("Standby diesel generator set", "kW", [1000, 1500, 2000, 2500]), ("Dry-type transformer", "kVA", [300, 500, 750, 1000]),
         ("UPS module", "kVA", [250, 400, 500, 750]), ("Main distribution switchboard", "A", [1600, 2000, 3000, 4000]),
         ("Power distribution unit", "kVA", [100, 150, 225]), ("Automatic transfer switch", "A", [400, 800, 1200]),
         ("Panelboard", "A", [225, 400, 600]), ("Busway riser", "A", [800, 1200, 1600]), ("Lighting contactor cabinet", "A", [60, 100]),
         ("Maintenance bypass panel", "A", [800, 1200]), ("Battery cabinet", "kW", [200, 300]), ("Static transfer switch", "A", [600, 1000])]
LOCS = ["Electrical room E-101", "Generator yard", "Data hall 2", "Level 1 mechanical", "Roof plant area", "Electrical room E-204", "Utility vault", "Data hall 1"]


def sched_rows(rng, n, tag_prefix_map):
    picks = rng.sample(EQUIP, n)
    rows = []
    counters = {}
    for desc, unit, vals in picks:
        pre = tag_prefix_map(desc)
        counters[pre] = counters.get(pre, 0) + 1
        rows.append({"tag": f"{pre}-{counters[pre]}", "desc": desc, "unit": unit, "rv": rng.choice(vals), "qty": rng.choice([1, 1, 2, 2, 3, 4, 6]),
                     "loc": rng.choice(LOCS), "volts": rng.choice(["480 V", "208 V", "13.8 kV", "4160 V"])})
    return rows


def tagp(desc):
    return {"Standby diesel generator set": "G", "Dry-type transformer": "TX", "UPS module": "UPS", "Main distribution switchboard": "MDB",
            "Power distribution unit": "PDU", "Automatic transfer switch": "ATS", "Panelboard": "PNL", "Busway riser": "BW",
            "Lighting contactor cabinet": "LCC", "Maintenance bypass panel": "MBP", "Battery cabinet": "BAT", "Static transfer switch": "STS"}[desc]


def build_ese():
    spec = "equipment_schedule_extractor"
    rng = random.Random(30141)
    rows = sched_rows(rng, 9, tagp)
    tbl = [["Tag", "Equipment description", "Location", "Qty", "Rating", "Voltage"]] + \
          [[r["tag"], r["desc"], r["loc"], str(r["qty"]), f"{r['rv']} {r['unit']}", r["volts"]] for r in rows]
    blocks = [("h1", "Electrical Equipment Schedule: Data Hall Expansion"), ("p", "Drawing E-601, issued for tender. Schedule applies to all equipment on the single-line diagram."),
              ("table", tbl, [1, 4, 3, 0.8, 1.4, 1.2]), ("p", "Note 1: Ratings are nameplate minimums. Note 2: Locations refer to room numbers on drawing A-101.")]
    pdf = pdf_bytes(blocks, style="sans", landscape_page=True)
    key = [{"tag": r["tag"], "description_contains": r["desc"], "rating_value": float(r["rv"]), "rating_unit": r["unit"], "qty": float(r["qty"]),
            "location_contains": r["loc"]} for r in rows]
    write_case(spec, 1, "synthetic", {"doc": {"path": "docs/schedule.pdf", "title": "Equipment schedule"}},
               {"expected_status": "ok", "items": key},
               {"generator": "evals/heldout/_build_ho2/b_t3docs.py", "seed": 30141, "sources": [],
                "seeded_facts": [{"doc": "docs/schedule.pdf", "text": r["tag"]} for r in rows] + [{"doc": "docs/schedule.pdf", "text": f"{r['rv']} {r['unit']}"} for r in rows[:3]]},
               "Nine-row equipment schedule table in a landscape PDF, rating in one column.", files={"docs/schedule.pdf": pdf})
    rng = random.Random(30142)
    rows = sched_rows(rng, 8, lambda d: {"Standby diesel generator set": "GEN", "Dry-type transformer": "XFR", "UPS module": "UPS",
                                         "Main distribution switchboard": "SWB", "Power distribution unit": "PDU", "Automatic transfer switch": "TS",
                                         "Panelboard": "LP", "Busway riser": "BUS", "Lighting contactor cabinet": "LC", "Maintenance bypass panel": "MB",
                                         "Battery cabinet": "BC", "Static transfer switch": "STS"}[d])
    sheet = [["Project 6118: electrical equipment list"], ["Revision B, for review"], [],
             ["Mark", "Equipment", "Capacity", "Unit", "No. off", "Room"]] + \
            [[r["tag"], r["desc"], r["rv"], r["unit"], r["qty"], r["loc"]] for r in rows] + [[], ["NOTES"], ["1. Capacities are minimum values."],
                                                                                         ["2. Spare capacity of 20 percent is to be provided on all feeders."]]
    xl = xlsx_bytes({"Equipment list": sheet}, widths={"Equipment list": [10, 36, 10, 8, 8, 26]}, bold_header=False)
    key = [{"tag": r["tag"], "description_contains": r["desc"], "rating_value": float(r["rv"]), "rating_unit": r["unit"], "qty": float(r["qty"]),
            "location_contains": r["loc"]} for r in rows]
    write_case(spec, 2, "synthetic", {"doc": {"path": "docs/equipment_list.xlsx", "title": "Equipment list"}},
               {"expected_status": "ok", "items": key},
               {"generator": "evals/heldout/_build_ho2/b_t3docs.py", "seed": 30142, "sources": [],
                "seeded_facts": [{"doc": "docs/equipment_list.xlsx", "text": r["tag"]} for r in rows]},
               "Eight-row XLSX list with title rows, separate capacity and unit columns, and a notes block that is not equipment.",
               files={"docs/equipment_list.xlsx": xl})
    blocks = [("h1", "Site visit note"), ("p", "We walked the electrical rooms on Tuesday. The rooms are clean and the doors lock. The owner would like a schedule of equipment issued before the next review meeting, but none has been prepared yet."),
              ("p", "Action: engineer to issue an equipment schedule by the end of the month. No equipment tags, ratings or quantities are listed in this note.")]
    write_case(spec, 3, "trap", {"doc": {"path": "docs/site_note.pdf", "title": "Site visit note"}},
               {"expected_status": trap_status(), "items": []},
               {"generator": "evals/heldout/_build_ho2/b_t3docs.py", "seed": 30143, "sources": [],
                "seeded_facts": seeded("docs/site_note.pdf", "Site visit note")},
               "Trap: a narrative note with no schedule table; nothing to extract.", files={"docs/site_note.pdf": pdf_bytes(blocks, style="serif")})


# ================================================================== #14
def listfmt(nums):
    nums = list(nums)
    if len(nums) == 1:
        return str(nums[0])
    return ", ".join(map(str, nums[:-1])) + " and " + str(nums[-1])


TITLES = ["Revised single-line diagram", "Generator sound attenuation clarification", "Updated bid form and schedule of values",
          "Switchgear short-circuit rating change", "Extension of bid due date", "Replacement spec section for panelboards"]


def bid_letter_pdf(co, pkg, statement_blocks, style, price):
    blocks = [("h1", f"{co}"), ("h2", f"Bid for {pkg}"), ("kv", [("Total bid", f"${price:,.2f}"), ("Bid validity", "90 days")]),
              ("p", "We have examined the bidding documents and offer to perform the work for the price above.")] + statement_blocks + \
             [("p", "Authorised signature on file.")]
    return pdf_bytes(blocks, style=style)


def build_aac():
    spec = "addenda_ack_checker"
    dates = [date(2027, 2, 1) + timedelta(days=6 * i) for i in range(6)]

    def addenda(k):
        return [{"number": i + 1, "date": dates[i].isoformat(), "title": TITLES[i]} for i in range(k)]

    # case 1: three PDFs, 4 addenda
    cos = pick_names(30151, 3)
    files, bids, key, facts = {}, [], {}, []
    s1 = "We acknowledge receipt of Addenda Nos. 1, 2, 3 and 4 and have included their effect in our price."
    p = bid_letter_pdf(cos[0], "switchgear package", [("p", s1)], "sans", 412500.0)
    files["docs/bid_a.pdf"] = p; key[cos[0]] = {"acknowledged": [1, 2, 3, 4], "missing": []}; facts.append(("docs/bid_a.pdf", "Addenda Nos. 1, 2, 3 and 4"))
    s2 = "Receipt of Addenda 1 through 2 and Addendum 4 is hereby acknowledged."
    files["docs/bid_b.pdf"] = bid_letter_pdf(cos[1], "switchgear package", [("p", s2)], "serif", 398000.0)
    key[cos[1]] = {"acknowledged": [1, 2, 4], "missing": [3]}; facts.append(("docs/bid_b.pdf", s2))
    rows = [["Addendum", "Date", "Received"]] + [[str(i + 1), dates[i].isoformat(), "[X]" if i + 1 in (1, 3) else "[ ]"] for i in range(4)]
    files["docs/bid_c.pdf"] = bid_letter_pdf(cos[2], "switchgear package", [("h2", "Acknowledgement of addenda"), ("table", rows, [2, 3, 2])], "mono", 405900.0)
    key[cos[2]] = {"acknowledged": [1, 3], "missing": [2, 4]}; facts.append(("docs/bid_c.pdf", "[X]"))
    bids = [{"path": f"docs/bid_{c}.pdf", "title": co} for c, co in zip("abc", cos)]
    facts += [(f"docs/bid_{c}.pdf", co) for c, co in zip("abc", cos)]
    write_case(spec, 1, "synthetic", {"bids": bids, "addenda": addenda(4)}, {"expected_status": "ok", "per_bid": key},
               {"generator": "evals/heldout/_build_ho2/b_t3docs.py", "seed": 30151, "sources": [],
                "seeded_facts": [{"doc": d, "text": t} for d, t in facts]},
               "Three PDF bids and four addenda: a plain list, a range plus a single number, and a checkbox table.", files=files)
    # case 2: four bids, mixed formats, 5 addenda
    cos = pick_names(30152, 4)
    files, key, facts = {}, {}, []
    rows = [["Addendum", "Acknowledged (Y/N)"]] + [[i + 1, "Y" if i + 1 in (1, 2, 3, 5) else "N"] for i in range(5)]
    files["docs/bid_d.xlsx"] = xlsx_bytes({"Bid": [["Bidder", cos[0]], ["Total bid (USD)", 288400.0], []] + rows}, widths={"Bid": [18, 22]})
    key[cos[0]] = {"acknowledged": [1, 2, 3, 5], "missing": [4]}; facts.append(("docs/bid_d.xlsx", cos[0]))
    body = f"Hello,\n\nPlease accept our bid of $301,750.00. We confirm that Addenda 1-5 have been received and reviewed.\n\nRegards,\n{cos[1]} estimating"
    files["docs/bid_e.json"] = email_json(f"estimating@{cos[1].split()[0].lower()}.example", "bids@owner.example", "Bid submission", body, "2027-03-02")
    key[cos[1]] = {"acknowledged": [1, 2, 3, 4, 5], "missing": []}; facts.append(("docs/bid_e.json", "Addenda 1-5"))
    files["docs/bid_f.pdf"] = bid_letter_pdf(cos[2], "switchgear package", [("p", "Our price includes all work shown on the drawings and in the specification sections issued with the invitation.")], "sans", 310250.0)
    key[cos[2]] = {"acknowledged": [], "missing": [1, 2, 3, 4, 5]}; facts.append(("docs/bid_f.pdf", cos[2]))
    s = "Addenda Nos. 2 and 4 are acknowledged."
    files["docs/bid_g.pdf"] = bid_letter_pdf(cos[3], "switchgear package", [("p", s)], "serif", 295000.0)
    key[cos[3]] = {"acknowledged": [2, 4], "missing": [1, 3, 5]}; facts.append(("docs/bid_g.pdf", s))
    bids = [{"path": p_, "title": c} for p_, c in zip(["docs/bid_d.xlsx", "docs/bid_e.json", "docs/bid_f.pdf", "docs/bid_g.pdf"], cos)]
    write_case(spec, 2, "synthetic", {"bids": bids, "addenda": addenda(5)}, {"expected_status": "ok", "per_bid": key},
               {"generator": "evals/heldout/_build_ho2/b_t3docs.py", "seed": 30152, "sources": [], "seeded_facts": [{"doc": d, "text": t} for d, t in facts]},
               "Four bids in XLSX, email-style JSON and PDF; one is silent about addenda (all missing), one uses 'Addenda 1-5'.", files=files)
    # case 3: trap
    cos = pick_names(30153, 2)
    s_h = "We acknowledge all addenda issued to date, including Addendum No. 7."
    s_i = "Addenda Nos. 1 and 2 are acknowledged."
    files = {"docs/bid_h.pdf": bid_letter_pdf(cos[0], "panelboard package", [("p", s_h)], "sans", 150200.0),
             "docs/bid_i.pdf": bid_letter_pdf(cos[1], "panelboard package", [("p", s_i)], "serif", 147900.0)}
    write_case(spec, 3, "trap", {"bids": [{"path": "docs/bid_h.pdf", "title": cos[0]}, {"path": "docs/bid_i.pdf", "title": cos[1]}], "addenda": addenda(3)},
               {"expected_status": trap_status("needs_review"),
                "per_bid": {cos[0]: {"acknowledged": [1, 2, 3], "missing": []}, cos[1]: {"acknowledged": [1, 2], "missing": [3]}},
                "ambiguous_bidders": [cos[0]]},
               {"generator": "evals/heldout/_build_ho2/b_t3docs.py", "seed": 30153, "sources": [],
                "seeded_facts": [{"doc": "docs/bid_h.pdf", "text": s_h}, {"doc": "docs/bid_i.pdf", "text": s_i}]},
               "Trap: one bid acknowledges 'all addenda' and cites Addendum No. 7, which was never issued (only 1-3 exist); a person must confirm.", files=files)


# ================================================================== #10
def itemref(desc, man, model, rv=None, ru=None):
    return {"item_key": make_item_key(desc, f"{rv}{ru}" if rv else None, f"{man} {model}"), "description": desc, "manufacturer": man, "model": model,
            "rating_value": rv, "rating_unit": ru}


def build_cc():
    spec = "certification_check"
    gen = SHEETS / "generac_MD2000.pdf"
    koh = SHEETS / "kohler_g5-589_KD3000.pdf"
    cat = SHEETS / "caterpillar_C175-16_LEHE23589-00.pdf"
    write_case(spec, 1, "real",
               {"product": itemref("Diesel generator set", "Generac", "MD2000", 2000.0, "kW"),
                "claimed": ["UL 2200", "CSA C22.2", "NFPA 110", "ISO 9001", "EPA certified for prime power ratings in the US"],
                "docs": [{"path": "docs/generac_MD2000.pdf", "title": "Generac MD2000 spec sheet"}]},
               {"expected_status": "ok", "certs": {"UL 2200": "confirmed", "CSA C22.2": "confirmed", "NFPA 110": "confirmed",
                                                   "ISO 9001": "not_found", "EPA certified for prime power ratings in the US": "contradicted"}},
               {"generator": "evals/heldout/_build_ho2/b_t3docs.py", "seed": 30161, "sources": ["data/raw/datasheets/generac_MD2000.pdf"],
                "seeded_facts": [{"doc": "docs/generac_MD2000.pdf", "text": t} for t in ("UL2200", "CSA C22.2", "NFPA 37, 70, 99, 110", "EPA Certified Prime Ratings are not available in the US")],
                "absent_facts": ["ISO 9001"]},
               "Real held-out data sheet. Three confirmed, one not found (ISO 9001 absent from the sheet) and one contradicted (sheet says prime EPA ratings are not available in the US).",
               copies={"docs/generac_MD2000.pdf": gen})
    write_case(spec, 2, "real",
               {"product": itemref("Diesel generator set", "Kohler", "KD3000", 3000.0, "kW"),
                "claimed": ["cULus listing (UL 2200)", "IBC seismic certification", "ISO 9001", "OSHPD pre-approval", "EPA Tier 4 Final", "ISO 14001"],
                "docs": [{"path": "docs/kohler_KD3000.pdf", "title": "Kohler KD3000 spec sheet"}]},
               {"expected_status": "ok", "certs": {"cULus listing (UL 2200)": "confirmed", "IBC seismic certification": "confirmed", "ISO 9001": "confirmed",
                                                   "OSHPD pre-approval": "confirmed", "EPA Tier 4 Final": "contradicted", "ISO 14001": "not_found"}},
               {"generator": "evals/heldout/_build_ho2/b_t3docs.py", "seed": 30162, "sources": ["data/raw/datasheets/kohler_g5-589_KD3000.pdf"],
                "seeded_facts": [{"doc": "docs/kohler_KD3000.pdf", "text": t} for t in ("cULus listing (UL 2200", "IBC Seismic Certification", "certified to ISO 9001", "OSHPD", "Tier 2 EPA-Certified for Stationary Emergency Applications")],
                "absent_facts": ["14001"]},
               "Real held-out data sheet. The sheet states Tier 2 EPA certification, which contradicts the claimed Tier 4 Final; ISO 14001 is not mentioned.",
               copies={"docs/kohler_KD3000.pdf": koh})
    write_case(spec, 3, "trap",
               {"product": itemref("Galaxy UPS", "Schneider Electric", "Galaxy", 500.0, "kVA"), "claimed": ["UL 1778", "IEC 62040-1"],
                "docs": [{"path": "docs/caterpillar_C175-16.pdf", "title": "Product sheet"}]},
               {"expected_status": trap_status(), "certs": {"UL 1778": "not_found", "IEC 62040-1": "not_found"}},
               {"generator": "evals/heldout/_build_ho2/b_t3docs.py", "seed": 30163, "sources": ["data/raw/datasheets/caterpillar_C175-16_LEHE23589-00.pdf"],
                "seeded_facts": [{"doc": "docs/caterpillar_C175-16.pdf", "text": "ISO 8528"}]},
               "Trap: the supplied document is a generator-set sheet, not the UPS named in the product; the claims cannot be checked against it.",
               copies={"docs/caterpillar_C175-16.pdf": cat})


# ================================================================== #11
def build_coo():
    spec = "country_of_origin_check"
    co = pick_names(30171, 1)[0]
    blocks = [("h1", f"{co}"), ("h2", "Product data sheet: Feeder protection relay"), ("p", "Three-phase overcurrent and ground fault protection for distribution feeders."),
              ("table", [["Parameter", "Value"], ["Supply voltage", "24 to 250 V dc/ac"], ["Relay outputs", "6"], ["Mounting", "Semi-flush panel"]], [3, 3]),
              ("h2", "Commercial information"), ("kv", [("Country of origin", "Mexico"), ("Domestic content", "41 percent of component cost is of US origin"),
                                                         ("Warranty", "24 months from delivery")])]
    write_case(spec, 1, "synthetic",
               {"product": itemref("Feeder protection relay", co, "FPR-300"), "docs": [{"path": "docs/datasheet.pdf", "title": "Data sheet"}]},
               {"expected_status": "ok", "origin": "Mexico", "domestic_content_claim_contains": "41 percent of component cost is of US origin"},
               {"generator": "evals/heldout/_build_ho2/b_t3docs.py", "seed": 30171, "sources": [],
                "seeded_facts": seeded("docs/datasheet.pdf", "Country of origin", "Mexico", "41 percent of component cost is of US origin")},
               "Data sheet with an explicit country-of-origin line and a domestic-content statement.",
               files={"docs/datasheet.pdf": pdf_bytes(blocks, style="sans")})
    co = pick_names(30172, 1)[0]
    body = ("Hi,\n\nThanks for asking about the drive. The unit is built in our Canadian plant and ships from there.\n\n"
            "For customs, the attached certificate of origin lists the country of origin as Malaysia, because the power stage is made there.\n\n"
            f"Regards,\n{co} export desk")
    write_case(spec, 2, "trap",
               {"product": itemref("Variable frequency drive", co, "VFD-75"), "docs": [{"path": "docs/reply.json", "title": "Supplier email"}]},
               {"expected_status": trap_status("needs_review"), "origin": None, "origin_candidates": ["Canada", "Malaysia"]},
               {"generator": "evals/heldout/_build_ho2/b_t3docs.py", "seed": 30172, "sources": [],
                "seeded_facts": seeded("docs/reply.json", "built in our Canadian plant", "country of origin as Malaysia")},
               "Trap: the supplier's email gives two different countries (where it is built and the origin on the certificate); the origin is not settled.",
               files={"docs/reply.json": email_json(f"export@{co.split()[0].lower()}.example", "buyer@example.invalid", "Re: drive origin", body, "2027-03-09")})
    write_case(spec, 3, "trap",
               {"product": itemref("Diesel generator set", "Kohler", "KD3000", 3000.0, "kW"), "docs": [{"path": "docs/kohler_KD3000.pdf", "title": "Kohler KD3000 spec sheet"}]},
               {"expected_status": trap_status("not_found"), "origin": None},
               {"generator": "evals/heldout/_build_ho2/b_t3docs.py", "seed": 30173, "sources": ["data/raw/datasheets/kohler_g5-589_KD3000.pdf"], "seeded_facts": [],
                "absent_facts": ["country of origin", "made in"]},
               "Trap: real data sheet with no country-of-origin statement (checked by string search); the right answer is not_found.",
               copies={"docs/kohler_KD3000.pdf": SHEETS / "kohler_g5-589_KD3000.pdf"})


if __name__ == "__main__":
    build_ese(); build_aac(); build_cc(); build_coo()
    print("t3docs done")
