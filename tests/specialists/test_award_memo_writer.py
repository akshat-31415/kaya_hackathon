"""Offline tests for the 'numbers must appear in the inputs' rule and the #19 scorer."""
from __future__ import annotations

import json

import pytest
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


# ---- engine-backed tests (skipped before the engine is merged); the model is the FakeLLM ----

try:
    import kaya.engine.runner  # noqa: F401
    HAVE_ENGINE = True
except ImportError:
    HAVE_ENGINE = False
needs_engine = pytest.mark.skipif(not HAVE_ENGINE, reason="engine not merged yet")


def _run(case, state_dir):
    from kaya.engine.runner import run_specialist

    return run_specialist("award_memo_writer", case["input"], base_dir=CASES).model_dump(mode="json")


@needs_engine
def test_pipeline_filters_invented_numbers_and_cites_input_lines(fake_llm, state_dir):
    case = _case("aw_dev_001")
    best = case["answer_key"]["recommended_bidder"]
    total = next(t["total"] for t in case["input"]["bid_leveling"]["leveled_totals"] if t["bidder"] == best)
    good = f"{best} has the lowest leveled total of {total:,.2f}."
    fake_llm.add({"parsed": {
        "memo_markdown": f"# Award memo\n\n{good}\n\nThis saves $999,999.99 over the next bid.\n\nNext step: confirm scope.",
        "reasons": [{"text": good, "fact_ids": ["K1", "K2", "K3", "K4"]},
                    {"text": "It saves $999,999.99 against the others.", "fact_ids": ["K1"]},
                    {"text": "Cites nothing known.", "fact_ids": ["K999"]}]}},
        specialist="award_memo_writer", result_model="MemoDraft")
    env = _run(case, state_dir)
    assert env["status"] == "ok", (env["handoff"], env["warnings"])
    res = env["result"]
    assert res["recommended_bidder"] == best and "999,999.99" not in res["memo_markdown"]
    assert len(res["reasons"]) == 1 and res["reasons"][0]["source_finding_ids"] == [env["findings"][0]["id"]]
    assert env["evidence"] and all(e["verified"] for e in env["evidence"]), env["evidence"]
    assert scorer.score(case, env)["primary"] == 1.0


@needs_engine
def test_pipeline_trap_no_recommendation(fake_llm, state_dir):
    case = _case("aw_dev_002")
    env = _run(case, state_dir)
    assert env["status"] == "needs_review" and env["usage"]["llm_calls"] == 0
    assert scorer.score(case, env)["primary"] == 1.0


def test_item_keys_do_not_count_as_numbers():
    assert numbers_in("Item ups-item03-1ab2cd is excluded, price 5,000.00") == [5000.0]
    assert unsupported_numbers("Confirm ups-item03-1ab2cd.", set(), 3) == []


def test_derived_numbers_are_differences_of_totals():
    from kaya.specialists.award_memo_writer.numbers import derived_numbers

    lev = {"leveled_totals": [{"bidder": "A", "total": 110.5}, {"bidder": "B", "total": 100.0}],
           "base_totals": [{"bidder": "A", "total": 100.0}, {"bidder": "B", "total": 100.0}]}
    assert derived_numbers(lev) == {10.5, 0.0}
