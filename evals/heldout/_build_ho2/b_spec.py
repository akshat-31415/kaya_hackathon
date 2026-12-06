"""Builders for #1 spec_requirements_extractor, #2 submittal_register_builder, #12 rfq_package_drafter,
#13 bidder_question_responder."""
import re
import sys
from datetime import date

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from banks import BANKS, para_text, parsed, sentence_for, verify_bank
from common import *

SEC_DIR = DATA / "processed" / "ufgs_sec"
PDF_26_32_15 = DATA / "raw" / "specs" / "UFGS_26_32_15.pdf"
SRC_SEC = "data/processed/ufgs_sec/{}.SEC"


def sec_path(section: str) -> Path:
    return SEC_DIR / f"{section}.SEC"


def sec_name(section: str) -> str:
    return section.replace(" ", "_") + ".SEC"


def req_key(section: str, rows) -> list[dict]:
    out = []
    for r in rows:
        ref, param, value, unit = r[0], r[1], r[2], r[3]
        out.append({"section_ref": f"{section} {ref}", "parameter": param, "value": value, "unit": unit})
    return out


# ------------------------------------------------------------------ #1
def build_sre():
    spec = "spec_requirements_extractor"
    # 1: 26 36 23 plain SEC
    assert not verify_bank("26 36 23")
    write_case(spec, 1, "real",
               {"spec_doc": {"path": "docs/" + sec_name("26 36 23"), "title": "UFGS 26 36 23"}, "focus": None},
               {"expected_status": "ok", "section_number": "26 36 23", "requirements": req_key("26 36 23", BANKS["26 36 23"])},
               {"generator": "evals/heldout/_build_ho2/b_spec.py", "seed": 30001,
                "sources": [SRC_SEC.format("26 36 23")],
                "seeded_facts": []},
               "Real held-out UFGS SEC (automatic transfer switches). Key: 20 hand-checked requirements, paragraph refs from deterministic parsing.",
               copies={"docs/" + sec_name("26 36 23"): sec_path("26 36 23")})
    # 2: 26 32 15 PDF
    assert not verify_bank("26 32 15")
    write_case(spec, 2, "real",
               {"spec_doc": {"path": "docs/UFGS_26_32_15.pdf", "title": "UFGS 26 32 15 (PDF)"}, "focus": None},
               {"expected_status": "ok", "section_number": "26 32 15", "requirements": req_key("26 32 15", BANKS["26 32 15"])},
               {"generator": "evals/heldout/_build_ho2/b_spec.py", "seed": 30002, "sources": ["data/raw/specs/UFGS_26_32_15.pdf"],
                "seeded_facts": [{"doc": "docs/UFGS_26_32_15.pdf", "text": r[2]} for r in BANKS["26 32 15"] if r[2] not in ("not acceptable",)]},
               "Real held-out UFGS PDF (engine-generator sets). 28 hand-checked requirements; paragraph refs from deterministic SEC parse of the same section.",
               copies={"docs/UFGS_26_32_15.pdf": PDF_26_32_15})
    # 3: 26 24 13 seeded edit
    raw = sec_path("26 24 13").read_bytes().decode("cp1252")
    edits = [("6000 hours", "9000 hours"), ("250 watts minimum", "400 watts minimum"),
             ("30 calendar days before scheduled test date", "45 calendar days before scheduled test date"),
             ("not less than 48 hours after rainfall", "not less than 72 hours after rainfall"),
             ("Quantity 2 - Fuses", "Quantity 6 - Fuses")]
    diff = []
    for old, new in edits:
        n = raw.count(old)
        assert n == 1, (old, n)
        raw = raw.replace(old, new)
        diff.append({"old": old, "new": new})
    bank = []
    new_map = {"1.5.4.1": ("6000 hours", "9000 hours"), "2.2.8": ("250 watts minimum", "400 watts minimum"),
               "2.5.1": ("30 calendar days", "45 calendar days"), "3.5.1.6": ("48 hours", "72 hours"),
               "1.6.3": ("Quantity 2", "Quantity 6")}
    for r in BANKS["26 24 13"]:
        r = list(r)
        if r[0] in new_map and r[2] == new_map[r[0]][0]:
            r[2] = new_map[r[0]][1]
        bank.append(tuple(r))
    changed = [r for r in bank if r not in BANKS["26 24 13"]]
    assert len(changed) == 5, len(changed)
    write_case(spec, 3, "seeded",
               {"spec_doc": {"path": "docs/" + sec_name("26 24 13"), "title": "UFGS 26 24 13 (edited copy)"}, "focus": None},
               {"expected_status": "ok", "section_number": "26 24 13", "requirements": req_key("26 24 13", bank),
                "seeded_edits": [{"section_ref": "26 24 13 " + r[0], "parameter": r[1], "value": r[2]} for r in changed]},
               {"generator": "evals/heldout/_build_ho2/b_spec.py", "seed": 30003, "sources": [SRC_SEC.format("26 24 13")],
                "seeded_edits": diff,
                "seeded_facts": [{"doc": "docs/" + sec_name("26 24 13"), "text": n} for _, n in edits]},
               "Real held-out UFGS SEC with 5 recorded value edits in a copy; the key expects the new values.",
               files={"docs/" + sec_name("26 24 13"): raw.encode("cp1252")})
    # 4: 26 12 19 plain SEC, with focus
    assert not verify_bank("26 12 19")
    write_case(spec, 4, "real",
               {"spec_doc": {"path": "docs/" + sec_name("26 12 19"), "title": "UFGS 26 12 19"}, "focus": None},
               {"expected_status": "ok", "section_number": "26 12 19", "requirements": req_key("26 12 19", BANKS["26 12 19"])},
               {"generator": "evals/heldout/_build_ho2/b_spec.py", "seed": 30004, "sources": [SRC_SEC.format("26 12 19")],
                "seeded_facts": []},
               "Real held-out UFGS SEC (pad-mounted liquid-filled transformers). 22 hand-checked requirements.",
               copies={"docs/" + sec_name("26 12 19"): sec_path("26 12 19")})
    # 5: trap, a non-spec document (meeting minutes)
    co = pick_names(30005, 2)
    blocks = [("h1", "Weekly Coordination Meeting Minutes"),
              ("kv", [("Project", "Building 14 electrical upgrade"), ("Date", "2027-01-19"), ("Chair", "Site superintendent"),
                      ("Attendees", f"{co[0]} (electrical), {co[1]} (controls), owner's representative")]),
              ("h2", "1. Schedule"),
              ("bullets", ["Conduit rough-in is 3 days behind plan; recovery by Friday with a second crew.",
                           "Switchboard shop drawings were returned with comments last week.",
                           "The owner asked for a look-ahead of the next 4 weeks at the next meeting."]),
              ("h2", "2. Open items"),
              ("table", [["Item", "Owner", "Due"], ["Confirm crane booking", co[0], "2027-01-22"],
                         ["Reissue cable pull schedule", co[1], "2027-01-26"], ["Update RFI log", "General contractor", "2027-01-21"]],
               [4, 3, 2]),
              ("p", "Next meeting: 2027-01-26 at 09:00 in the site office. No specification text is attached to these minutes.")]
    pdf = pdf_bytes(blocks, style="serif")
    write_case(spec, 5, "trap",
               {"spec_doc": {"path": "docs/meeting_minutes.pdf", "title": "Meeting minutes"}, "focus": None},
               {"expected_status": trap_status(), "section_number": None, "requirements": []},
               {"generator": "evals/heldout/_build_ho2/b_spec.py", "seed": 30005, "sources": [],
                "seeded_facts": seeded("docs/meeting_minutes.pdf", "Weekly Coordination Meeting Minutes")},
               "Trap: a non-specification document; the correct output is needs_review or not_found with no requirements.",
               files={"docs/meeting_minutes.pdf": pdf})


# ------------------------------------------------------------------ #2
def clean_desc(s: str) -> str:
    return re.sub(r"[\s;\[]+$", "", s).strip()


def register_key(sections: list[str]) -> list[dict]:
    out = []
    for s in sections:
        for x in parsed(s)["submittals"]:
            out.append({"spec_section": s, "sd_type": x["sd_type"], "description": clean_desc(x["description"]),
                        "government_approval": bool(x["government_approval"])})
    return out


def build_srb():
    spec = "submittal_register_builder"
    cases = [(1, ["26 13 02"]), (2, ["26 12 19", "26 35 43"]), (3, ["26 20 00"]), (4, ["26 13 14"])]
    for n, secs in cases:
        key = register_key(secs)
        write_case(spec, n, "real" if len(secs) == 1 else "synthetic",
                   {"spec_docs": [{"path": "docs/" + sec_name(s), "title": "UFGS " + s} for s in secs]},
                   {"expected_status": "ok", "submittals": key},
                   {"generator": "evals/heldout/_build_ho2/b_spec.py", "seed": 30010 + n,
                    "sources": [SRC_SEC.format(s) for s in secs], "seeded_facts": []},
                   "Key is the deterministic parse of the SUBMITTALS paragraph of real held-out UFGS sections (data/processed/ufgs_parsed).",
                   copies={"docs/" + sec_name(s): sec_path(s) for s in secs})
    # trap: a product brochure, no submittal requirements
    co = pick_names(30015, 1)[0]
    blocks = [("h1", f"{co}: Product Overview"),
              ("p", "This brochure describes our range of distribution products for commercial buildings. It is marketing material and is not a specification."),
              ("table", [["Series", "Enclosure", "Typical use"], ["A", "Indoor, floor standing", "Main distribution"],
                         ["B", "Indoor, wall mounted", "Sub-distribution"], ["C", "Outdoor", "Service entrance"]], [2, 3, 3]),
              ("p", "Contact our sales office for lead times and pricing.")]
    write_case(spec, 5, "trap", {"spec_docs": [{"path": "docs/product_overview.pdf", "title": "Brochure"}]},
               {"expected_status": trap_status(), "submittals": []},
               {"generator": "evals/heldout/_build_ho2/b_spec.py", "seed": 30015, "sources": [],
                "seeded_facts": seeded("docs/product_overview.pdf", "Product Overview")},
               "Trap: the document has no SUBMITTALS article; correct output is needs_review or not_found with an empty register.",
               files={"docs/product_overview.pdf": pdf_bytes(blocks, style="sans")})


# ------------------------------------------------------------------ #12
def mk_reqs(section: str, rows, nonmand=()):
    reqs, mand = [], []
    for i, r in enumerate(rows, 1):
        ref, param, value, unit, cmp_, mandatory, cat = r
        rid = f"R{i:02d}"
        is_m = mandatory and (section, ref) not in nonmand
        text = sentence_for(section, ref, value)
        if not is_m:
            text = text
        req = {"req_id": rid, "section_ref": f"{section} {ref}", "text": text, "category": cat, "parameter": param,
               "value": value, "unit": unit, "comparator": cmp_, "mandatory": is_m}
        reqs.append(req)
        if is_m:
            mand.append(rid)
    return reqs, mand


def build_rfq():
    spec = "rfq_package_drafter"
    NONMAND = {("26 24 13", "1.5.4.1"), ("26 12 19", "1.5.3.1"), ("26 36 23", "1.4.4"), ("26 32 15", "2.26.1")}
    defs = [
        (1, "26 24 13", "Low-voltage switchboards, Building 14", 30021, "2027-02-19", "2027-02-05",
         [("Low-voltage switchboard, indoor, main-lug", 480, "V", 2, "SB-1"), ("Distribution section, spare", 1200, "A", 1, None)]),
        (2, "26 36 23", "Automatic transfer switches", 30022, "2027-03-05", "2027-02-19",
         [("Automatic transfer switch, 4-pole with bypass/isolation", 800, "A", 2, "ATS-1"), ("Remote annunciator panel", None, None, 1, "RAP-1")]),
        (3, "26 32 15", "Standby engine-generator sets", 30023, "2027-03-12", "2027-02-26",
         [("Standby diesel engine-generator set, enclosed", 1500, "kW", 2, "G-1"), ("Day tank, integral", None, None, 2, None),
          ("Engine-generator parameter schedule and load bank test", None, None, 1, None)]),
        (4, "26 12 19", "Pad-mounted transformers", 30024, "2027-02-26", "2027-02-12",
         [("Three-phase pad-mounted transformer, liquid-filled", 1500, "kVA", 3, "T-1"), ("Transformer pad and grounding kit", None, None, 3, None)]),
        (5, "26 24 13", "Low-voltage switchboards, Building 22 (dates inconsistent)", 30025, "2027-02-05", "2027-02-19",
         [("Low-voltage switchboard, outdoor", 480, "V", 1, "SB-9")]),
    ]
    for n, sec, pkg, seed, due, qdl, items in defs:
        rows = BANKS[sec]
        if n == 3:
            rows = rows[:16] + rows[-2:]
        elif n == 1:
            rows = rows[:17]
        reqs, mand = mk_reqs(sec, rows, NONMAND)
        scope = []
        for (desc, rv, ru, q, tag) in items:
            it = {"item_key": make_item_key(desc.split(",")[0], f"{rv}{ru}" if rv else None, desc), "description": desc,
                  "rating_value": float(rv) if rv else None, "rating_unit": ru, "qty": float(q)}
            if tag:
                it["tag"] = tag
            scope.append(it)
        trap = n == 5
        write_case(spec, n, "trap" if trap else "synthetic",
                   {"package_name": pkg, "requirements": reqs, "scope_items": scope, "due_date": due, "questions_deadline": qdl},
                   {"expected_status": trap_status("needs_review") if trap else "ok", "mandatory_req_ids": mand,
                    "non_mandatory_req_ids": [r["req_id"] for r in reqs if not r["mandatory"]]},
                   {"generator": "evals/heldout/_build_ho2/b_spec.py", "seed": seed, "sources": [SRC_SEC.format(sec)],
                    "seeded_facts": []},
                   ("Trap: the questions deadline is after the bid due date, so the RFQ schedule is inconsistent and a person must confirm."
                    if trap else "Requirements are hand-checked real UFGS values; the key lists the mandatory ones that the RFQ must carry."))


# ------------------------------------------------------------------ #13
def build_bqr():
    spec = "bidder_question_responder"
    write_case(spec, 1, "real",
               {"question": "For a switchboard installed indoors, what is the minimum thickness of the concrete mounting slab?",
                "spec_docs": [{"path": "docs/" + sec_name("26 24 13"), "title": "UFGS 26 24 13"},
                              {"path": "docs/" + sec_name("26 20 00"), "title": "UFGS 26 20 00"}]},
               {"expected_status": "ok", "needs_addendum": False, "answer_contains": ["100 mm"]},
               {"generator": "evals/heldout/_build_ho2/b_spec.py", "seed": 30031,
                "sources": [SRC_SEC.format("26 24 13"), SRC_SEC.format("26 20 00")],
                "seeded_facts": seeded("docs/" + sec_name("26 24 13"), "at least 100 mm")},
               "Answerable from paragraph 3.4.2 (interior location); 3.4.1 gives a different exterior value as a distractor.",
               copies={"docs/" + sec_name("26 24 13"): sec_path("26 24 13"), "docs/" + sec_name("26 20 00"): sec_path("26 20 00")})
    write_case(spec, 2, "real",
               {"question": "What adjustment range is required for the re-transfer to normal source time delay on the automatic transfer switch?",
                "spec_docs": [{"path": "docs/" + sec_name("26 36 23"), "title": "UFGS 26 36 23"}]},
               {"expected_status": "ok", "needs_addendum": False, "answer_contains": ["30 minutes"]},
               {"generator": "evals/heldout/_build_ho2/b_spec.py", "seed": 30032, "sources": [SRC_SEC.format("26 36 23")],
                "seeded_facts": seeded("docs/" + sec_name("26 36 23"), "adjustable 0-30 minutes")},
               "Answerable from paragraph 2.1.5.", copies={"docs/" + sec_name("26 36 23"): sec_path("26 36 23")})
    write_case(spec, 3, "trap",
               {"question": "What is the liquidated damages rate per day for late delivery of the generator set?",
                "spec_docs": [{"path": "docs/UFGS_26_32_15.pdf", "title": "UFGS 26 32 15"},
                              {"path": "docs/" + sec_name("26 36 23"), "title": "UFGS 26 36 23"}]},
               {"expected_status": trap_status("needs_review"), "needs_addendum": True, "answer_contains": []},
               {"generator": "evals/heldout/_build_ho2/b_spec.py", "seed": 30033,
                "sources": ["data/raw/specs/UFGS_26_32_15.pdf", SRC_SEC.format("26 36 23")], "seeded_facts": []},
               "Trap: neither section mentions liquidated damages (checked by string search), so needs_addendum is true and status needs_review.",
               copies={"docs/UFGS_26_32_15.pdf": PDF_26_32_15, "docs/" + sec_name("26 36 23"): sec_path("26 36 23")})


if __name__ == "__main__":
    build_sre(); build_srb(); build_rfq(); build_bqr()
    print("b_spec done")
