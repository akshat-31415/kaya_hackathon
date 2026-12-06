"""Build the award_memo_writer dev cases (2): an ordinary one and a trap whose upstream result has no recommendation.

Run from the worktree root: $KAYA_HOME/.venv/bin/python -m evals.dev.award_memo_writer.build_cases
The input is a bid_leveling Result built from a seeded synthetic plan (seeds 401, 403). No prequalification input.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from evals.dev.bid_leveling.gen_bids import expected_levels, make_plan, result_from_plan

HERE = Path(__file__).resolve().parent


def build(case_id: str, seed: int, kind: str, n: int, trap: bool) -> None:
    """Write one case."""
    plan = make_plan(seed, kind, n, trap_unreadable=trap)
    case_dir = HERE / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    case_dir.mkdir(parents=True)
    result = result_from_plan(plan, undecided=trap)
    best = expected_levels(plan)["award"]
    case = {"case_id": case_id, "specialist": "award_memo_writer", "split": "dev",
            "kind": "trap" if trap else "synthetic", "trap": trap,
            "input": {"bid_leveling": result, "prequal": None},
            "answer_key": {"expected_status": ["needs_review"] if trap else "ok", "trap": trap,
                           "recommended_bidder": None if trap else best},
            "provenance": {"generator": "evals.dev.bid_leveling.gen_bids.result_from_plan", "seed": seed, "sources": []},
            "notes": ("the upstream result has no recommendation because a bid was unreadable: the memo writer must "
                      "not invent an award, needs_review" if trap else
                      "memo for the lowest leveled bidder; every number must come from the input")}
    (case_dir / "case.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    build("aw_dev_001", 401, "ups", 4, False)
    build("aw_dev_002", 403, "switchgear", 4, True)
    print("ok")
