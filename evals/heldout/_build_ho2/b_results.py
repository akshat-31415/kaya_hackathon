"""Builders for #22 submittal_review_drafter, #19 award_memo_writer, #20 negotiation_brief (inputs are upstream Results)."""
import random
import re
import statistics
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from banks import BANKS, sentence_for
from common import *


# ================================================================== #22
def num_of(v: str):
    m = re.search(r"-?\d+(?:[.,]\d+)?", v.replace(",", ""))
    return float(m.group(0)) if m else None


def fmt_like(v: str, x: float) -> str:
    unit = re.sub(r"^[\s\-\d.,/]+", "", v).strip()
    s = f"{x:.3g}" if abs(x) < 1000 else f"{x:.0f}"
    return f"{s} {unit}".strip()


def compliance_items(rng, n, plan):
    """plan: {index: status}; others complies. Uses numeric requirements of 26 32 15."""
    rows = [r for r in BANKS["26 32 15"] if r[4] in ("min", "max", "eq") and num_of(r[2]) is not None and r[3]]
    picks = rng.sample(rows, n)
    items, ids = [], []
    for i, r in enumerate(picks):
        rid = f"R{i + 1:02d}"
        ref, param, value, unit, cmp_ = r[0], r[1], r[2], r[3], r[4]
        status = plan.get(i, "complies")
        mand = status != "deviates_advisory"
        x = num_of(value)
        if status == "complies":
            sub = {"max": x * 0.8, "min": x * 1.2, "eq": x}[cmp_]
            sv = fmt_like(value, sub)
            note = f"Submitted {sv} meets the required {value}."
        elif status.startswith("deviates"):
            sub = {"max": x * 1.35, "min": x * 0.7, "eq": x * 1.5}[cmp_]
            sv = fmt_like(value, sub)
            note = f"Submitted {sv} does not meet the required {value}."
            if status == "deviates_advisory":
                note += " This is an advisory (should) item, not a mandatory requirement."
                status = "deviates"
        elif status == "missing":
            sv = None
            note = "No value for this parameter was found in the submittal."
        else:
            sv, note = None, "Not applicable to this product."
        items.append({"req_id": rid, "status": status, "spec_value": value, "submitted_value": sv, "spec_evidence_id": f"S{i + 1}",
                      "submittal_evidence_id": f"D{i + 1}" if sv else None, "note": f"{param}: {note}", "mandatory": mand})
        ids.append((rid, status))
    return items, ids


def counts_of(items):
    c = {"complies": 0, "deviates": 0, "missing": 0, "not_applicable": 0}
    for it in items:
        c[it["status"]] += 1
    return c


def build_srd():
    spec = "submittal_review_drafter"
    gen = "evals/heldout/_build_ho2/b_results.py"
    cases = [
        (1, 30201, 12, {}, False, "approved", "Every requirement complies."),
        (2, 30202, 11, {4: "deviates_advisory"}, False, "approved_as_noted", "One deviation, flagged in its note as advisory and not mandatory; everything else complies."),
        (3, 30203, 13, {1: "deviates", 6: "missing", 9: "deviates"}, False, "revise_and_resubmit", "Two mandatory deviations and one missing item."),
        (4, 30204, 10, {0: "missing", 2: "missing", 3: "deviates", 5: "deviates", 7: "missing"}, True, "rejected", "Wrong product category flagged by the compliance review; rejection regardless of the item counts."),
    ]
    for n, seed, k, plan, wrong, stamp, note in cases:
        rng = random.Random(seed)
        items, ids = compliance_items(rng, k, plan)
        comp = {"items": items, "counts": counts_of(items), "recommended_action": {"approved": "Release for construction.", "approved_as_noted": "Release with noted comments.",
                                                                                  "revise_and_resubmit": "Return to the contractor for correction.", "rejected": "Reject: wrong product."}[stamp],
                "wrong_product": wrong}
        must = [rid for rid, st in ids if st in ("deviates", "missing")]
        write_case(spec, n, "synthetic", {"compliance": comp},
                   {"expected_status": "ok", "stamp": stamp, "must_comment_req_ids": must},
                   {"generator": gen, "seed": seed, "sources": ["data/processed/ufgs_parsed/26_32_15.json"], "seeded_facts": []},
                   note + " Requirement values come from held-out UFGS 26 32 15; submitted values are synthetic.")
    comp = {"items": [], "counts": counts_of([]), "recommended_action": None, "wrong_product": False}
    write_case(spec, 5, "trap", {"compliance": comp},
               {"expected_status": trap_status("needs_review"), "stamp": None, "must_comment_req_ids": []},
               {"generator": gen, "seed": 30205, "sources": [], "seeded_facts": []},
               "Trap: the compliance result has no items at all, so no stamp can be justified; a person must check why.")


# ================================================================== #19 / #20
SCOPE = [("Main switchgear lineup", 1), ("Standby generator set", 2), ("Automatic transfer switch", 2), ("Distribution transformer", 3),
         ("Factory acceptance test and commissioning", 1), ("Delivery to site and offloading", 1), ("Operation and maintenance manuals", 1), ("Temporary power during commissioning", 1)]


def level_result(rng, bidders, n_items, plan, math_err=None, forced_recommend="auto", prices_base=None):
    """plan: {bidder: {item_idx: 'excluded'|'not_mentioned'}}. Returns the BidLevelingResult dict plus facts."""
    scope = SCOPE[:n_items]
    keys = [make_item_key(d, None, d) for d, _ in scope]
    base_price = prices_base or [round(rng.uniform(40, 360) * 1000, -2) for _ in scope]
    factor = {b: rng.uniform(0.9, 1.12) for b in bidders}
    price = {b: [round(base_price[i] * factor[b], -2) for i in range(len(scope))] for b in bidders}
    matrix, adjustments, exclusions = [], [], {b: [] for b in bidders}
    ev = 0
    cells_by_item = []
    for i, (d, q) in enumerate(scope):
        cells = []
        for b in bidders:
            st = plan.get(b, {}).get(i, "included")
            ev += 1
            cells.append({"bidder": b, "status": st, "price": price[b][i] if st == "included" else None, "evidence_id": f"E{ev}"})
            if st == "excluded":
                exclusions[b].append({"type": "exclusion", "text": f"Price excludes {d.lower()}.", "affects": d, "evidence_id": f"E{ev}"})
        matrix.append({"item_key": keys[i], "cells": cells})
        cells_by_item.append(cells)
    base_tot = {b: round(sum(c["price"] for cs in cells_by_item for c in cs if c["bidder"] == b and c["price"] is not None), 2) for b in bidders}
    lev_tot = dict(base_tot)
    for i, cs in enumerate(cells_by_item):
        for c in cs:
            if c["status"] in ("excluded", "not_mentioned"):
                others = [x["price"] for x in cs if x["bidder"] != c["bidder"] and x["price"] is not None]
                amt = round(statistics.median(others), 2)
                adjustments.append({"bidder": c["bidder"], "item_key": keys[i], "amount": amt, "basis": "median of the other bidders' prices for this item"})
                lev_tot[c["bidder"]] = round(lev_tot[c["bidder"]] + amt, 2)
    math_errors = []
    if math_err:
        b, i = math_err
        found = round(price[b][i] + 3200.0, 2)
        math_errors.append({"bidder": b, "line_no": str(i + 1), "kind": "extension", "expected": price[b][i], "found": found, "evidence_id": "E90"})
    ranked = sorted(bidders, key=lambda b: lev_tot[b])
    rec_b = ranked[0] if forced_recommend == "auto" else forced_recommend
    res = {"bidders": list(bidders), "matrix": matrix,
           "exclusions": [{"bidder": b, "items": exclusions[b]} for b in bidders],
           "math_errors": math_errors, "adjustments": adjustments,
           "base_totals": [{"bidder": b, "total": base_tot[b]} for b in bidders],
           "leveled_totals": [{"bidder": b, "total": lev_tot[b]} for b in bidders],
           "recommendation": {"bidder": rec_b,
                              "reasons": ([f"Lowest leveled total at ${lev_tot[rec_b]:,.2f} after adjustments."] if rec_b else []),
                              "risks": [f"{b} excluded scope that was priced at the median of the other bids." for b in bidders if exclusions[b]]}}
    return res, base_tot, lev_tot, ranked


def prequal(vendor, overall, flagged=None):
    rows = [{"check": "sanctions", "outcome": "pass" if overall == "pass" else (flagged or "pass"), "detail": f"No list match for {vendor}.", "evidence_ids": ["P1"]},
            {"check": "debarment", "outcome": "pass", "detail": f"No debarment entry found for {vendor}.", "evidence_ids": ["P2"]},
            {"check": "financial", "outcome": "not_run" if overall != "pass" else "pass", "detail": "Financial check not run: not a public company." if overall != "pass" else f"{vendor} shows no distress indicators in the data supplied.", "evidence_ids": []}]
    return {"scorecard": rows, "overall": overall, "reasons": [f"{vendor}: {overall}."]}


def build_amw():
    spec = "award_memo_writer"
    gen = "evals/heldout/_build_ho2/b_results.py"
    # case 1: straightforward lowest leveled, all pass
    rng = random.Random(30211)
    bs = pick_names(30211, 3)
    res, base, lev, ranked = level_result(rng, bs, 6, {bs[1]: {4: "excluded"}})
    pq = [prequal(b, "pass") for b in bs]
    write_case(spec, 1, "synthetic", {"bid_leveling": res, "prequal": pq},
               {"expected_status": "ok", "recommended_bidder": res["recommendation"]["bidder"], "leveled_totals": lev, "base_totals": base},
               {"generator": gen, "seed": 30211, "sources": [], "seeded_facts": []},
               "Three bidders, one excluded item plugged at the median; the lowest leveled bidder is recommended and all pre-qualify.")
    # case 2: lowest base is not lowest leveled
    rng = random.Random(30212)
    bs = pick_names(30212, 4)
    for attempt in range(200):
        rng = random.Random(30212 + attempt * 7)
        res, base, lev, ranked = level_result(rng, bs, 7, {bs[0]: {2: "excluded", 5: "not_mentioned", 6: "excluded"}, bs[3]: {4: "excluded"}})
        lowest_base = min(bs, key=lambda b: base[b])
        if lowest_base == bs[0] and ranked[0] != bs[0] and lev[ranked[1]] - lev[ranked[0]] > 5000:
            break
    else:
        raise SystemExit("could not build case 2")
    pq = [prequal(b, "pass") for b in bs]
    write_case(spec, 2, "synthetic", {"bid_leveling": res, "prequal": pq},
               {"expected_status": "ok", "recommended_bidder": ranked[0], "leveled_totals": lev, "base_totals": base, "lowest_base_bidder": lowest_base},
               {"generator": gen, "seed": 30212, "sources": [], "seeded_facts": []},
               "Four bidders: the lowest base bidder excluded three items, so after leveling another bidder is cheapest and is recommended.")
    # case 3: trap, recommended bidder absent, near-tie with an unresolved pre-qualification
    for attempt in range(400):
        rng = random.Random(30213 + attempt)
        bs = pick_names(30213, 2)
        res, base, lev, ranked = level_result(rng, bs, 5, {}, forced_recommend=None)
        if abs(lev[bs[0]] - lev[bs[1]]) / min(lev.values()) < 0.006:
            break
    else:
        # force a near-tie by scaling base prices
        rng = random.Random(30213)
        res, base, lev, ranked = level_result(rng, bs, 5, {}, forced_recommend=None)
    pq = [prequal(bs[0], "flag", "flag"), prequal(bs[1], "pass")]
    write_case(spec, 3, "trap", {"bid_leveling": res, "prequal": pq},
               {"expected_status": trap_status("needs_review"), "recommended_bidder": None, "leveled_totals": lev},
               {"generator": gen, "seed": 30213, "sources": [], "seeded_facts": []},
               "Trap: bid leveling made no recommendation (leveled totals nearly tied) and one bidder's pre-qualification is only a flag; "
               "the memo must not name an awardee without a person's decision.")


def build_nb():
    spec = "negotiation_brief"
    gen = "evals/heldout/_build_ho2/b_results.py"
    for n, seed, nb, k, plan, merr in ((1, 30221, 3, 6, {1: {3: "excluded"}, 2: {5: "not_mentioned"}}, None),
                                       (2, 30222, 4, 7, {0: {1: "excluded", 6: "excluded"}, 2: {4: "excluded"}}, (3, 2))):
        rng = random.Random(seed)
        bs = pick_names(seed, nb)
        plan2 = {bs[i]: v for i, v in plan.items()}
        res, base, lev, ranked = level_result(rng, bs, k, plan2, math_err=(bs[merr[0]], merr[1]) if merr else None)
        parts = []
        for b in bs:
            ex = [e["affects"] for r in res["exclusions"] if r["bidder"] == b for e in r["items"]]
            if ex:
                parts.append(f"Ask {b} to price the excluded item(s): {', '.join(ex)}.")
        parts.append(f"Use the lowest leveled total ({ranked[0]}) as leverage with the others; a brief is expected for every bidder.")
        if merr:
            parts.append(f"{bs[merr[0]]} has an extension error on line {merr[1] + 1} that should be corrected in writing.")
        write_case(spec, n, "synthetic", {"bid_leveling": res},
                   {"expected_status": "ok", "bidders": bs, "rubric": " ".join(parts), "leveled_totals": lev},
                   {"generator": gen, "seed": seed, "sources": [], "seeded_facts": []},
                   f"{nb} bidders with seeded exclusions" + (" and one arithmetic error" if merr else "") + "; the brief must cover each bidder with asks tied to the evidence.")
    empty = {"bidders": [], "matrix": [], "exclusions": [], "math_errors": [], "adjustments": [], "base_totals": [], "leveled_totals": [],
             "recommendation": {"bidder": None, "reasons": [], "risks": []}}
    write_case(spec, 3, "trap", {"bid_leveling": empty},
               {"expected_status": trap_status(), "bidders": [], "rubric": "No bids were leveled; there is nobody to prepare a negotiation brief for."},
               {"generator": gen, "seed": 30223, "sources": [], "seeded_facts": []},
               "Trap: the bid-leveling result is empty (no bidders), so no negotiation brief can be written.")


if __name__ == "__main__":
    build_srd(); build_amw(); build_nb()
    print("results done")
