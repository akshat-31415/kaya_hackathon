"""Build the bid_math_checker dev cases (3): a real bid tab with seeded edits, a synthetic set with seeded errors,
and a trap with an unreadable price page.

Run from the worktree root: $KAYA_HOME/.venv/bin/python -m evals.dev.bid_math_checker.build_cases
Real source (dev split): data/processed/bidtabs/msdot_110038301000.csv (a parse of the MS bid tab, see data/raw/SOURCES.md).
The real tab is clean (extensions and sums match), so the seeded edits are the only arithmetic errors; real unit
prices that differ a lot between bidders are genuine outliers that the key does not list (the scorer ignores
unlisted outliers on real cases, plan 11.4 step 5). Seeds 301-303.
"""
from __future__ import annotations

import csv
import json
import random
import shutil
from pathlib import Path

from evals.dev.bid_leveling.gen_bids import FOOTER, build_plan_docs, make_plan, seed_math

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MS_CSV = ROOT / "data" / "processed" / "bidtabs" / "msdot_110038301000.csv"
SOURCE = "data/raw/bidtabs/msdot_110038301000.pdf"
BIDDERS_USED = 4


def build_real(case_id: str = "bm_dev_001", seed: int = 301) -> dict:
    """Seeded copy of the real bid tab (4 of its bidders) as a long-format XLSX with a bidder column."""
    from openpyxl import Workbook

    rng = random.Random(seed)
    rows = list(csv.DictReader(MS_CSV.open()))
    bidders = list(dict.fromkeys(r["bidder"] for r in rows))[:BIDDERS_USED]
    rows = [r for r in rows if r["bidder"] in bidders]
    lines = [{"line_no": r["line_no"].lstrip("0") or "0", "description": r["description"], "qty": float(r["qty"]),
              "unit": r["unit"], "bidder": r["bidder"], "unit_price": float(r["unit_price"]),
              "extended": float(r["extended"])} for r in rows]
    by = {(ln["bidder"], ln["line_no"]): ln for ln in lines}
    keys = sorted(by)
    edits, errors, used = [], [], set()

    def pick(pred=lambda ln: True):
        while True:
            k = rng.choice(keys)
            if k not in used and pred(by[k]):
                used.add(k)
                return k

    for _ in range(2):
        k = pick(lambda ln: ln["extended"] > 500)
        old = by[k]["extended"]
        by[k]["extended"] = round(old * rng.choice([1.1, 0.9, 1.2]) + 1.0, 2)
        edits.append({"bidder": k[0], "line_no": k[1], "field": "extended", "old": old, "new": by[k]["extended"]})
        errors.append({"bidder": k[0], "line_no": k[1], "kind": "extension"})
    k = pick(lambda ln: ln["unit"] == "LF")
    edits.append({"bidder": k[0], "line_no": k[1], "field": "unit", "old": "LF", "new": "EA"})
    by[k]["unit"] = "EA"
    errors.append({"bidder": k[0], "line_no": k[1], "kind": "unit_mismatch"})
    k = pick(lambda ln: ln["unit_price"] > 10 and ln["qty"] >= 10)
    old = by[k]["unit_price"]
    by[k]["unit_price"] = round(old * 3.0, 2)
    by[k]["extended"] = round(by[k]["qty"] * by[k]["unit_price"], 2)
    edits.append({"bidder": k[0], "line_no": k[1], "field": "unit_price", "old": old, "new": by[k]["unit_price"]})
    errors.append({"bidder": k[0], "line_no": k[1], "kind": "outlier"})
    totals = {b: round(sum(ln["extended"] for ln in lines if ln["bidder"] == b), 2) for b in bidders}
    # extension edits change the stated sum of lines: stated totals are the real printed totals except one seeded
    real_totals = {b: round(sum(float(r["extended"]) for r in csv.DictReader(MS_CSV.open()) if r["bidder"] == b), 2)
                   for b in bidders}
    for e in [e for e in errors if e["kind"] == "outlier"]:
        real_totals[e["bidder"]] = totals[e["bidder"]] - sum(
            x["new"] - x["old"] for x in edits if x["field"] == "extended" and x["bidder"] == e["bidder"])
        real_totals[e["bidder"]] = round(real_totals[e["bidder"]], 2)
    for x in edits:  # stated total follows the stated line extensions (so only the extension is wrong)
        if x["field"] == "extended":
            real_totals[x["bidder"]] = round(real_totals[x["bidder"]] + (x["new"] - x["old"]), 2)
    sum_bidder = bidders[rng.randrange(len(bidders))]
    real_totals[sum_bidder] = round(real_totals[sum_bidder] + 1250.0, 2)
    edits.append({"bidder": sum_bidder, "field": "stated_total", "delta": 1250.0})
    errors.append({"bidder": sum_bidder, "line_no": None, "kind": "sum"})

    case_dir = HERE / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    (case_dir / "docs").mkdir(parents=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Bid Tab"
    ws.append(["Item", "Description", "Qty", "Unit", "Bidder", "Unit Price", "Extended"])
    for ln in lines:
        ws.append([ln["line_no"], ln["description"], ln["qty"], ln["unit"], ln["bidder"], ln["unit_price"],
                   ln["extended"]])
    for b in bidders:
        ws.append(["", "Total Bid", None, None, b, None, real_totals[b]])
    ws.append([])
    ws.append([FOOTER + " (seeded edits of a real bid tab)"])
    wb.save(case_dir / "docs" / "bid_tab.xlsx")
    case = {"case_id": case_id, "specialist": "bid_math_checker", "split": "dev", "kind": "real", "trap": False,
            "input": {"bids": [{"path": "docs/bid_tab.xlsx"}], "lines": []},
            "answer_key": {"expected_status": "ok", "trap": False, "errors": errors},
            "provenance": {"generator": "evals.dev.bid_math_checker.build_cases", "seed": seed, "sources": [SOURCE],
                           "seeded_edits": edits, "source_csv": "data/processed/bidtabs/msdot_110038301000.csv"},
            "notes": "real bid tab (4 bidders, 50 lines) with seeded edits; grade seeded errors only"}
    (case_dir / "case.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n")
    return case


def build_synth(case_id: str, seed: int, kind: str, n: int, trap: bool) -> dict:
    """Pre-printed schedule, every bidder prices every line; seeded errors (or an unreadable page for the trap)."""
    rng = random.Random(seed)
    plan = make_plan(seed, kind, n, statements=False, pre_printed=True, trap_unreadable=trap)
    errors = [] if trap else seed_math(plan, rng, n_ext=2, sum_error=True, unit_mismatch=True, outlier="low",
                                       unbalanced=True)
    case_dir = HERE / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    paths = build_plan_docs(plan, case_dir / "docs", seed)
    case = {"case_id": case_id, "specialist": "bid_math_checker", "split": "dev",
            "kind": "trap" if trap else "synthetic", "trap": trap,
            "input": {"bids": [{"path": f"docs/{paths[b.name].name}"} for b in plan.bidders], "lines": []},
            "answer_key": {"expected_status": ["needs_review"] if trap else "ok", "trap": trap, "errors": errors},
            "provenance": {"generator": "evals.dev.bid_leveling.gen_bids", "seed": seed, "sources": []},
            "notes": ("one bid has an unreadable price page: needs_review" if trap else
                      "seeded extension, sum, unit mismatch, outlier and unbalanced errors; all bidders print the "
                      "same schedule")}
    (case_dir / "case.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n")
    return case


if __name__ == "__main__":
    c = build_real()
    print("bm_dev_001", len(c["answer_key"]["errors"]), "seeded")
    c = build_synth("bm_dev_002", 302, "switchgear", 5, False)
    print("bm_dev_002", len(c["answer_key"]["errors"]), "seeded")
    c = build_synth("bm_dev_003", 303, "ups", 4, True)
    print("bm_dev_003 trap")
