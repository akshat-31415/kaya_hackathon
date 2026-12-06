"""Build the negotiation_brief dev cases (2): an ordinary one and a trap with an empty upstream result.

Run from the worktree root: $KAYA_HOME/.venv/bin/python -m evals.dev.negotiation_brief.build_cases
Input: a bid_leveling Result from a seeded synthetic plan (seed 402); the trap has no bidders at all.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from evals.dev.bid_leveling.gen_bids import make_plan, result_from_plan

HERE = Path(__file__).resolve().parent
RUBRIC = ("For each bidder the brief asks for specific, evidence-based concessions: it asks the bidders that excluded "
          "or left out scope to confirm or price those items, and uses the lower leveled totals of the competing "
          "bids as leverage. Asks and leverage points name only items, bidders and amounts present in the input; "
          "no invented numbers or vendors.")


def build(case_id: str, seed: int, kind: str, n: int, trap: bool) -> None:
    """Write one case."""
    case_dir = HERE / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    case_dir.mkdir(parents=True)
    if trap:
        result = {"bidders": [], "matrix": [], "exclusions": [], "math_errors": [], "adjustments": [],
                  "base_totals": [], "leveled_totals": [],
                  "recommendation": {"bidder": None, "reasons": [], "risks": []}}
        bidders: list[str] = []
    else:
        plan = make_plan(seed, kind, n)
        result = result_from_plan(plan)
        bidders = list(result["bidders"])
    case = {"case_id": case_id, "specialist": "negotiation_brief", "split": "dev",
            "kind": "trap" if trap else "synthetic", "trap": trap,
            "input": {"bid_leveling": result},
            "answer_key": {"expected_status": ["needs_review", "not_found"] if trap else "ok", "trap": trap,
                           "bidders": bidders, "rubric": RUBRIC},
            "provenance": {"generator": "evals.dev.bid_leveling.gen_bids.result_from_plan", "seed": seed, "sources": []},
            "notes": ("the upstream result is empty: nothing to negotiate, needs_review" if trap else
                      "a brief per bidder from a leveled comparison")}
    (case_dir / "case.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    build("nb_dev_001", 402, "generator", 5, False)
    build("nb_dev_002", 404, "ups", 3, True)
    print("ok")
