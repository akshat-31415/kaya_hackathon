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


# ---- engine-backed tests (skipped before the engine is merged); the model is the FakeLLM ----

import pytest  # noqa: E402

try:
    import kaya.engine.runner  # noqa: F401
    HAVE_ENGINE = True
except ImportError:
    HAVE_ENGINE = False
needs_engine = pytest.mark.skipif(not HAVE_ENGINE, reason="engine not merged yet")


@needs_engine
def test_pipeline_cites_verified_lines_and_drops_invented_numbers(fake_llm, state_dir):
    from kaya.engine.runner import run_specialist

    case = _case("nb_dev_001")
    r = case["input"]["bid_leveling"]
    tot = {t["bidder"]: t["total"] for t in r["leveled_totals"]}
    low = min(tot, key=tot.get)

    def respond(messages):
        text = json.dumps(messages)
        out = []
        for b in r["bidders"]:
            if f'bidders=\\"' in text and b in text.split("<facts", 1)[1].split("</facts>")[0].replace('\\"', '"'):
                out.append({"bidder": b,
                            "asks": [{"text": f"Confirm the price of the items {b} left out.", "fact_ids": ["K1"]},
                                     {"text": "Cut the price by $123,456.78.", "fact_ids": ["K1"]}],
                            "leverage_points": [{"text": f"{low} has the lowest leveled total of {tot[low]:,.2f}.",
                                                 "fact_ids": ["K1"]}]})
        return {"parsed": {"per_bidder": out}}

    fake_llm.add(respond, specialist="negotiation_brief", result_model="BriefDraft")
    env = run_specialist("negotiation_brief", case["input"], base_dir=CASES).model_dump(mode="json")
    assert all(e["verified"] for e in env["evidence"]) and env["evidence"]
    assert "123,456.78" not in json.dumps(env["result"])
    s = scorer.score(case, env)
    assert s["primary"] == 1.0, (s, env["warnings"])


@needs_engine
def test_pipeline_trap_empty_upstream(fake_llm, state_dir):
    from kaya.engine.runner import run_specialist

    case = _case("nb_dev_002")
    env = run_specialist("negotiation_brief", case["input"], base_dir=CASES).model_dump(mode="json")
    assert env["status"] == "needs_review" and env["usage"]["llm_calls"] == 0
