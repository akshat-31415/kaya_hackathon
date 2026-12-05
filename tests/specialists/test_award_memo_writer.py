"""Offline tests for the 'numbers must appear in the inputs' rule and the #19 scorer."""
from __future__ import annotations

import json
from pathlib import Path

from evals.scorers import award_memo_writer as scorer
from kaya.specialists.award_memo_writer.numbers import allowed_numbers, numbers_in, unsupported_numbers

CASES = Path(__file__).resolve().parents[2] / "evals" / "dev" / "award_memo_writer"


def test_numbers_in_text():
    assert numbers_in("Total $1,234.50 or 12% of 3") == [1234.5, 12.0, 3.0]


def test_allowed_numbers_skip_ids_and_accept_text_numbers():
    inp = {"base": [{"bidder": "A", "total": 1000.5}], "x": {"item_key": "item07-abc123"},
           "text": "valid for 45 days"}
    allowed = allowed_numbers(inp)
    assert {1000.5, 45.0} <= allowed and 7.0 not in allowed and 123.0 not in allowed


def test_unsupported_numbers():
    allowed = {1000.5, 45.0}
    assert unsupported_numbers("The total is $1,000.50 and valid 45 days.", allowed, 4) == []
    assert unsupported_numbers("The total is $1,000.60.", allowed, 4) == ["1,000.60"]
    assert unsupported_numbers("Ranked 2 of 3 bidders.", allowed, 3) == []  # counts and ranks up to the bidder count
    assert unsupported_numbers("There are 40 risks.", allowed, 3) == ["40"]


def _case(cid):
    return json.loads((CASES / cid / "case.json").read_text())


def test_scorer_match_numbers_and_trap():
    case = _case("aw_dev_001")
    best = case["answer_key"]["recommended_bidder"]
    ok = {"status": "ok", "result": {"recommended_bidder": best, "memo_markdown": f"Award to {best}.", "reasons": []}}
    assert scorer.score(case, ok)["primary"] == 1.0
    bad = {"status": "ok", "result": {"recommended_bidder": best, "memo_markdown": "It saves $999,999.99.", "reasons": []}}
    assert scorer.score(case, bad)["primary"] == 0.5
    wrong = {"status": "ok", "result": {"recommended_bidder": "Nobody Inc", "memo_markdown": "x", "reasons": []}}
    assert scorer.score(case, wrong)["primary"] == 0.5
    trap = _case("aw_dev_002")
    assert trap["trap"] and trap["input"]["bid_leveling"]["recommendation"]["bidder"] is None
    assert scorer.score(trap, {"status": "needs_review"})["primary"] == 1.0
    assert scorer.score(trap, ok)["primary"] == 0.0
