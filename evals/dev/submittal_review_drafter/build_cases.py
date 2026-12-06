"""Build the dev cases for submittal_review_drafter (run from the repo root; idempotent).

    .venv/bin/python -m evals.dev.submittal_review_drafter.build_cases

Inputs are #21-style Result objects constructed here from real UFGS 26 33 53 requirement wording (dev section, see
evals/dev/submittal_compliance/catalog.py). The stamp in each key is written by hand from the stamp rule of the WP
card (plan.md 13), not computed by the specialist's code: no deviation or missing item -> approved; only non-mandatory
deviations -> approved_as_noted; any mandatory deviation or missing item -> revise_and_resubmit; wrong product ->
rejected. `must_comment_req_ids` lists every deviating or missing item.
"""
from __future__ import annotations

import json
from pathlib import Path

from evals.dev.submittal_compliance import catalog as C

HERE = Path(__file__).resolve().parent
NUM = {e[0]: e for e in C.NUMERIC}


def item(key: str, status: str, req_id: str, submitted: str | None = None, mandatory: bool | None = True,
         note: str | None = None) -> dict:
    """A compliance item for one catalogue requirement."""
    e = NUM[key]
    sym = {"min": ">=", "max": "<="}[e[3]]
    return {"req_id": req_id, "status": status, "spec_value": f"{sym} {e[4]} {e[5]}", "submitted_value": submitted,
            "spec_evidence_id": None, "submittal_evidence_id": None, "note": note,
            "section_ref": f"{C.SECTION} {e[1]}", "parameter": e[2], "mandatory": mandatory}


def counts(items: list[dict]) -> dict:
    return {s: sum(1 for i in items if i["status"] == s) for s in ("complies", "deviates", "missing", "not_applicable")}


def case(case_id: str, items: list[dict], stamp: str, notes: str, wrong: bool = False, trap: bool = False,
         expected: object = "ok") -> dict:
    must = [i["req_id"] for i in items if i["status"] in ("deviates", "missing")]
    return {"case_id": case_id, "specialist": "submittal_review_drafter", "split": "dev",
            "kind": "trap" if trap else "synthetic", "trap": trap,
            "input": {"compliance": {"items": items, "counts": counts(items), "recommended_action": None,
                                     "wrong_product": wrong}},
            "answer_key": {"expected_status": expected, "stamp": stamp, "must_comment_req_ids": must},
            "provenance": {"generator": "evals.dev.submittal_review_drafter.build_cases", "seed": None,
                           "sources": [C.SPEC_PATH]},
            "notes": notes}


def main() -> None:
    cases = [
        case("srd_dev_001", [
            item("vreg_bal", "complies", "R1", "0.8 %"), item("freg", "complies", "R2", "0.1 %"),
            item("thd", "complies", "R3", "2 %"), item("eff", "complies", "R4", "95.5 %"),
            item("meter", "deviates", "R5", "2.8 %", mandatory=False),
            item("ripple", "deviates", "R6", "1.6 %", mandatory=False)],
             "approved_as_noted", "Only non-mandatory deviations."),
        case("srd_dev_002", [
            item("vreg_bal", "complies", "R1", "1.0 %"), item("thd", "complies", "R2", "2 %"),
            item("eff", "deviates", "R3", "91 %", mandatory=True),
            item("ripple", "deviates", "R4", "2 %", mandatory=False),
            item("life", "missing", "R5", None, mandatory=True), item("hist", "missing", "R6", None, mandatory=True),
            item("byp_ovl", "complies", "R7", "110 %")],
             "revise_and_resubmit", "A mandatory deviation and mandatory missing items."),
        case("srd_dev_003", [], "rejected", "Wrong product category: rejected whatever else is in the result.",
             wrong=True),
        case("srd_dev_004", [
            item("vreg_bal", "complies", "R1", "1.0 %"), item("freg", "complies", "R2", "0.1 %"),
            item("eff", "complies", "R3", "96 %"), item("cover", "complies", "R4", "5 ft"),
            item("meter", "not_applicable", "R5", None, note="not addressed by a product data sheet")],
             "approved", "Everything complies or is not applicable."),
        case("srd_dev_005", [], "approved", "Trap: an empty compliance result has nothing to review.", trap=True,
             expected=["needs_review", "not_found"]),
        case("srd_dev_006", [
            item("thd", "complies", "R1", "2 %"),
            item("meter", "deviates", "R2", "2.8 %", mandatory=None, note="optional feature of the display"),
            item("byp_ovl", "deviates", "R3", "100 %", mandatory=None),
            item("life", "missing", "R4", None, mandatory=None, note="advisory item")],
             "revise_and_resubmit",
             "mandatory is null: an item counts as mandatory unless its note says advisory or optional; R3 has no "
             "such note, so the stamp is revise_and_resubmit."),
    ]
    for c in cases:
        d = HERE / c["case_id"]
        d.mkdir(exist_ok=True)
        (d / "case.json").write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")
        print(c["case_id"], c["answer_key"]["stamp"], c["answer_key"]["must_comment_req_ids"])


if __name__ == "__main__":
    main()
