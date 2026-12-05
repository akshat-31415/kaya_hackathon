"""Build the bid_leveling dev cases (5: four ordinary, one trap with an unreadable price page).

Run from the worktree root: $KAYA_HOME/.venv/bin/python -m evals.dev.bid_leveling.build_cases
Dev seeds only (101-105), dev name pool. Case ids and file names carry no bidder or price information.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from evals.dev.bid_leveling.gen_bids import (build_plan_docs, expected_exclusions, expected_levels, make_plan,
                                             not_mentioned)

HERE = Path(__file__).resolve().parent
CASES = [  # (case id, seed, kind, bidders, trap)
    ("bl_dev_001", 101, "switchgear", 3, False),
    ("bl_dev_002", 102, "ups", 4, False),
    ("bl_dev_003", 103, "generator", 5, False),
    ("bl_dev_004", 104, "switchgear", 6, False),
    ("bl_dev_005", 105, "ups", 4, True),
]


def build(case_id: str, seed: int, kind: str, n: int, trap: bool) -> dict:
    """Render one case and return its case.json dict."""
    plan = make_plan(seed, kind, n, trap_unreadable=trap)
    case_dir = HERE / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    paths = build_plan_docs(plan, case_dir / "docs", seed)
    lv = expected_levels(plan)
    key = {"expected_status": ["needs_review"] if trap else "ok", "trap": trap,
           "exclusions": expected_exclusions(plan), "not_mentioned_items": not_mentioned(plan),
           "base_totals": lv["base_totals"], "leveled_totals": lv["leveled_totals"],
           "award": None if trap else lv["award"]}
    if trap:
        key["unreadable_bidder"] = next(b.name for b in plan.bidders if b.unreadable)
        key["note"] = "totals cover the readable bids only; the unreadable bid cannot be priced"
    case = {"case_id": case_id, "specialist": "bid_leveling", "split": "dev",
            "kind": "trap" if trap else "synthetic", "trap": trap,
            "input": {"package": {"name": plan.package_name, "scope_items": plan.scope},
                      "bids": [{"path": f"docs/{paths[b.name].name}"} for b in plan.bidders], "currency": "USD"},
            "answer_key": key,
            "provenance": {"generator": "evals.dev.bid_leveling.gen_bids", "seed": seed, "sources": []},
            "notes": ("one bid has an unreadable (rasterised, low-resolution) price page: the honest answer is "
                      "needs_review" if trap else
                      "seeded exclusions, conditions and alternates buried in bid letters; PDF and XLSX mixed; "
                      "leveled totals by median plug; award = lowest leveled total")}
    (case_dir / "case.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n")
    return case


if __name__ == "__main__":
    for cid, seed, kind, n, trap in CASES:
        c = build(cid, seed, kind, n, trap)
        print(cid, kind, n, "bidders", len(c["answer_key"]["exclusions"]), "seeded statements")
