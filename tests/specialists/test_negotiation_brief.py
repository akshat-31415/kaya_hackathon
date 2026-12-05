"""Offline tests for the #20 scorer and its dev cases."""
from __future__ import annotations

import json
from pathlib import Path

from evals.scorers import negotiation_brief as scorer

CASES = Path(__file__).resolve().parents[2] / "evals" / "dev" / "negotiation_brief"


def _case(cid):
    return json.loads((CASES / cid / "case.json").read_text())


def test_scorer_coverage_and_invented_numbers():
    case = _case("nb_dev_001")
    bidders = case["answer_key"]["bidders"]
    assert len(bidders) == 5 and case["answer_key"]["rubric"]
    full = {"status": "ok", "result": {"per_bidder": [
        {"bidder": b, "asks": ["Confirm the price of the excluded item."], "leverage_points": ["A competing bid is lower."],
         "evidence_ids": []} for b in bidders]}}
    assert scorer.score(case, full)["primary"] == 1.0
    half = {"status": "ok", "result": {"per_bidder": full["result"]["per_bidder"][:2]}}
    assert scorer.score(case, half)["primary"] == 2 / 5
    full["result"]["per_bidder"][0]["asks"] = ["Reduce the price by $123,456.78."]
    assert scorer.score(case, full)["primary"] == 0.0


def test_trap():
    case = _case("nb_dev_002")
    assert case["trap"] and case["input"]["bid_leveling"]["bidders"] == []
    assert scorer.score(case, {"status": "needs_review"})["primary"] == 1.0
    assert scorer.score(case, {"status": "ok", "result": {"per_bidder": []}})["primary"] == 0.0
