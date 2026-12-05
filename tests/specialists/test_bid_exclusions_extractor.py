"""Offline tests for the #16 scorer and the generator's seeded statements."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.dev.bid_leveling.gen_bids import rendered_text
from evals.scorers import bid_exclusions_extractor as scorer

CASES = Path(__file__).resolve().parents[2] / "evals" / "dev" / "bid_exclusions_extractor"

try:
    import kaya.engine.runner  # noqa: F401
    HAVE_ENGINE = True
except ImportError:
    HAVE_ENGINE = False
needs_engine = pytest.mark.skipif(not HAVE_ENGINE, reason="engine not merged yet")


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


# ---- engine-backed tests (skipped before the engine is merged); the model is the FakeLLM ----

def _run(case, fake_llm, parsed, state_dir):
    pytest.importorskip("kaya.engine.runner")
    from kaya.engine.runner import run_specialist

    if parsed is not None:
        fake_llm.add({"parsed": parsed}, specialist="bid_exclusions_extractor", phase="final")
    d = CASES / case["case_id"]
    return run_specialist("bid_exclusions_extractor", case["input"], base_dir=d).model_dump(mode="json")


@needs_engine
def test_pipeline_with_fake_model_verifies_quotes_and_scores(fake_llm, state_dir):
    case = _case("be_dev_002")  # XLSX bid
    key = case["answer_key"]
    stmts = [{"type": i["type"], "affects": None, "quote": i["text_contains"] + "."} for i in key["items"]]
    stmts.append({"type": "exclusion", "affects": None, "quote": "This sentence is not in the bid at all."})
    stmts.append(dict(stmts[0]))  # duplicate is merged
    env = _run(case, fake_llm, {"bidder": key["bidder"], "statements": stmts}, state_dir)
    assert env["status"] == "ok", (env["handoff"], env["warnings"])
    assert env["result"]["bidder"] == key["bidder"]
    assert len(env["result"]["items"]) == len(key["items"])
    assert all(e["verified"] for e in env["evidence"])
    assert any("dropped" in w for w in env["warnings"])
    assert scorer.score(case, env)["primary"] == 1.0


@needs_engine
def test_pipeline_pdf_bid_quotes_verify(fake_llm, state_dir):
    case = _case("be_dev_001")  # PDF bid
    key = case["answer_key"]
    stmts = [{"type": i["type"], "affects": None, "quote": i["text_contains"] + "."} for i in key["items"]]
    env = _run(case, fake_llm, {"bidder": key["bidder"], "statements": stmts}, state_dir)
    assert env["status"] == "ok" and all(e["verified"] for e in env["evidence"])
    assert scorer.score(case, env)["primary"] == 1.0


@needs_engine
def test_unreadable_bid_is_needs_review_without_a_model_call(fake_llm, state_dir):
    env = _run(_case("be_dev_003"), fake_llm, None, state_dir)
    assert env["status"] == "needs_review" and env["handoff"]["question_for_human"]
    assert env["usage"]["llm_calls"] == 0


@needs_engine
def test_document_that_is_not_a_bid_needs_review(fake_llm, state_dir, tmp_path):
    from kaya.engine.runner import run_specialist

    f = tmp_path / "memo.txt"
    f.write_text("Meeting notes of the design team. " * 20)
    fake_llm.add({"parsed": {"is_bid": False, "bidder": None, "statements": []}},
                 specialist="bid_exclusions_extractor", phase="final")
    env = run_specialist("bid_exclusions_extractor", {"bid_doc": {"path": str(f)}}, base_dir=tmp_path)
    assert env.status == "needs_review" and "does not look like a bid" in env.handoff.reason


@needs_engine
def test_single_column_xlsx_letter_is_read_and_cited(fake_llm, state_dir, tmp_path):
    """The engine's xlsx reader skips sheets without a two-cell row; the bid reader adds that text itself."""
    from openpyxl import Workbook

    from kaya.engine.runner import run_specialist

    wb = Workbook()
    ws = wb.active
    ws.title = "Cover Letter"
    sent = "Our price excludes freight to the site and any crane or rigging work needed to set the equipment."
    for para in ["Bidder: Orchid Works", "We are pleased to submit our proposal for the package described in the "
                 "request and we confirm that we have reviewed the documents listed there.", sent,
                 "This proposal is valid for 45 days from the bid date, after which prices may change."]:
        ws.append([para])
    ps = wb.create_sheet("Prices")
    ps.append(["Item", "Description", "Qty", "Unit", "Unit Price", "Extended"])
    ps.append([1, "Panel", 2, "EA", 10, 20])
    f = tmp_path / "bid.xlsx"
    wb.save(f)
    fake_llm.add({"parsed": {"is_bid": True, "bidder": "Orchid Works", "statements": [
        {"type": "exclusion", "affects": "freight", "quote": sent},
        {"type": "validity", "affects": None, "quote": "This proposal is valid for 45 days from the bid date, after which prices may change."}]}},
        specialist="bid_exclusions_extractor", phase="final")
    env = run_specialist("bid_exclusions_extractor", {"bid_doc": {"path": str(f)}}, base_dir=tmp_path)
    assert env.status == "ok", (env.handoff, env.warnings)
    assert [i["type"] for i in env.result["items"]] == ["exclusion", "validity"]
    assert env.evidence and all(e.verified for e in env.evidence) and env.result["bidder"] == "Orchid Works"


def test_recover_sentences_splits_and_types_by_cue():
    from kaya.specialists.bid_exclusions_extractor.hooks import recover_sentences

    q = ("We are pleased to submit this proposal for the package. The price shown does not cover site cleanup. ... "
         "Prices are subject to adjustment if the order is delayed. This proposal is valid for 45 days from the bid date. "
         "Please direct any questions to our estimating desk.")
    got = [(d.type, d.quote) for d in recover_sentences(q)]
    assert [t for t, _ in got] == ["exclusion", "condition", "validity"]
    assert got[0][1] == "The price shown does not cover site cleanup."


@needs_engine
def test_joined_quote_from_a_weak_model_is_recovered(fake_llm, state_dir):
    case = _case("be_dev_001")
    key = case["answer_key"]
    joined = " ... ".join(i["text_contains"] + "." for i in key["items"])
    env = _run(case, fake_llm, {"is_bid": True, "bidder": key["bidder"],
                                "statements": [{"type": "condition", "affects": None, "quote": joined}]}, state_dir)
    assert env["status"] == "ok" and all(e["verified"] for e in env["evidence"])
    assert scorer.score(case, env)["metrics"]["recall"] == 1.0
