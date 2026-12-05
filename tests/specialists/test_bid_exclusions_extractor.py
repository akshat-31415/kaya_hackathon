"""Offline tests for the #16 scorer and the generator's seeded statements."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.dev.bid_leveling.gen_bids import rendered_text
from evals.scorers import bid_exclusions_extractor as scorer

CASES = Path(__file__).resolve().parents[2] / "evals" / "dev" / "bid_exclusions_extractor"


def _case(cid):
    return json.loads((CASES / cid / "case.json").read_text())


def test_seeded_strings_are_in_the_rendered_documents():
    for cid in ("be_dev_001", "be_dev_002"):
        case = _case(cid)
        text = rendered_text(CASES / cid / case["input"]["bid_doc"]["path"]).lower()
        assert case["answer_key"]["items"]
        for it in case["answer_key"]["items"]:
            assert " ".join(it["text_contains"].lower().split()) in text


def test_scorer_f1_counts_false_positives():
    case = _case("be_dev_001")
    items = [{"type": i["type"], "text": i["text_contains"] + ".", "affects": None} for i in case["answer_key"]["items"]]
    env = {"status": "ok", "result": {"bidder": case["answer_key"]["bidder"], "items": items}}
    assert scorer.score(case, env)["primary"] == 1.0
    env["result"]["items"] = items + [{"type": "exclusion", "text": "An unrelated statement about parking.", "affects": None}]
    s = scorer.score(case, env)
    assert s["metrics"]["recall"] == 1.0 and s["metrics"]["precision"] < 1.0 and s["primary"] < 1.0
    env["result"]["items"] = items[:2]
    assert scorer.score(case, env)["metrics"]["precision"] == 1.0


def test_trap_case_is_an_unreadable_document():
    case = _case("be_dev_003")
    assert case["trap"] and case["answer_key"]["expected_status"] == ["needs_review"]
    assert len(rendered_text(CASES / "be_dev_003" / case["input"]["bid_doc"]["path"]).strip()) < 40
    assert scorer.score(case, {"status": "needs_review"})["primary"] == 1.0
    assert scorer.score(case, {"status": "ok", "result": {"items": []}})["primary"] == 0.0
