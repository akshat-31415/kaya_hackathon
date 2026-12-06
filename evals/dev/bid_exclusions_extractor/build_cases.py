"""Build the bid_exclusions_extractor dev cases (3: a PDF bid, an XLSX bid, one trap with an unreadable bid).

Run from the worktree root: $KAYA_HOME/.venv/bin/python -m evals.dev.bid_exclusions_extractor.build_cases
Dev seeds only (201-203). The trap is a bid whose pages are low-resolution images with no text layer.
"""
from __future__ import annotations

import json
import random
import re
import shutil
from pathlib import Path

from evals.dev.bid_leveling.gen_bids import (_blur_last_page, expected_exclusions, make_plan, rendered_text,
                                             render_bid)

HERE = Path(__file__).resolve().parent
CASES = [("be_dev_001", 201, "switchgear", "pdf", False), ("be_dev_002", 202, "ups", "xlsx", False),
         ("be_dev_003", 203, "generator", "pdf", True)]


def build(case_id: str, seed: int, kind: str, fmt: str, trap: bool) -> dict:
    """Render one case and return its case.json dict."""
    plan = make_plan(seed, kind, 3)
    bp = plan.bidders[0]
    bp.fmt = fmt
    case_dir = HERE / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    path = render_bid(plan, bp, case_dir / "docs", random.Random(seed + 7), "bid")
    txt = rendered_text(path).lower()
    for s in bp.stmts:
        assert re.sub(r"\s+", " ", s.contains).lower() in txt, s.contains
    if trap:
        _blur_last_page(path, all_pages=True)
    items = [{"type": e["type"], "text_contains": e["text_contains"]} for e in expected_exclusions(plan)
             if e["bidder"] == bp.name]
    key = {"expected_status": ["needs_review"] if trap else "ok", "trap": trap, "bidder": bp.name,
           "items": [] if trap else items}
    case = {"case_id": case_id, "specialist": "bid_exclusions_extractor", "split": "dev",
            "kind": "trap" if trap else "synthetic", "trap": trap,
            "input": {"bid_doc": {"path": f"docs/{path.name}"}}, "answer_key": key,
            "provenance": {"generator": "evals.dev.bid_leveling.gen_bids", "seed": seed, "sources": []},
            "notes": ("every page of the bid is a low-resolution image without a text layer: needs_review"
                      if trap else "exclusions, conditions, alternates, assumptions and a validity statement "
                                   "buried in bid-letter prose")}
    (case_dir / "case.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n")
    return case


if __name__ == "__main__":
    for cid, seed, kind, fmt, trap in CASES:
        c = build(cid, seed, kind, fmt, trap)
        print(cid, fmt, len(c["answer_key"]["items"]), "items")
