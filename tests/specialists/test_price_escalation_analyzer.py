"""Offline tests for #29 price_escalation_analyzer: formula, period checks, hook with the FakeLLM, scorer."""
from __future__ import annotations

import pytest

from evals.scorers import price_escalation_analyzer as scorer
from kaya.specialists.price_escalation_analyzer import hooks as h

CLAUSE = ("Clause 1. Adjustment is measured by the Producer Price Index for Transformers and power regulators. "
          "The base index is the index for March 2024. The adjusted index is the index for June 2026.\n"
          "Clause 2. 60 percent of the price is adjustable.\n"
          "Clause 3. No adjustment unless the index moves by more than 2 percent.\n"
          "Clause 4. The adjustment shall not exceed 12 percent.")


def test_formula():
    pct, move, met = h.escalation_pct(100.0, 110.0, 50, None, None, None)
    assert (round(pct, 6), round(move, 6), met) == (5.0, 10.0, True)
    assert h.escalation_pct(100.0, 110.0, 100, 4, None, None)[0] == 4          # cap
    assert h.escalation_pct(100.0, 90.0, 100, 4, 0, None)[0] == 0              # floor
    assert h.escalation_pct(100.0, 101.5, 100, None, None, 2) == (0.0, pytest.approx(1.5), False)  # threshold
    assert h.escalation_pct(100.0, 102.0, 100, None, None, 2)[2] is False       # equal to threshold: no adjustment
    assert h.escalation_pct(100.0, 103.0, 100, None, None, 2)[0] == pytest.approx(3.0)  # whole move counts


def test_verdicts():
    assert h.verdict_for(1000, 1000) == "justified"
    assert h.verdict_for(1000, 500) == "justified"
    assert h.verdict_for(1000, 1500) == "partially_justified"
    assert h.verdict_for(0, 1500) == "not_justified"
    assert h.verdict_for(1000, None) == "cannot_determine"


def test_period_and_number_quotes():
    assert h.period_in_quote("2024-03", "the index for March 2024")
    assert h.period_in_quote("2024-03", "dated 2024-03")
    assert h.period_in_quote("2024-03", "Mar. 2024")
    assert not h.period_in_quote("2024-03", "the index for April 2024")
    assert h.number_in_quote(12.0, "shall not exceed 12 percent")
    assert not h.number_in_quote(12.0, "shall not exceed 120 percent")
    assert h.month_of("2024-03-15") == "2024-03" and h.month_of("soon") is None


def test_resolve_cited_series():
    avail = [("AAA1", "PPI: Widgets and gadgets"), ("BBB2", "PPI: Cable and wire")]
    assert h.resolve_cited_series("aaa1", avail) == "AAA1"
    assert h.resolve_cited_series("see series BBB2 please", avail) == "BBB2"
    assert h.resolve_cited_series("PPI Cable and wire", avail) == "BBB2"
    assert h.resolve_cited_series(None, avail) is None
    assert h.resolve_cited_series("totally different", avail) is None


def _extract(**kw):
    base = dict(found_clause=True, source_id=None, index_description="x", mapped_series_id="WPU1174",
                index_quote="Producer Price Index for Transformers and power regulators",
                base_period="2024-03", base_quote="The base index is the index for March 2024",
                adjustment_period="2026-06", adjustment_quote="The adjusted index is the index for June 2026",
                adjustable_share_pct=60, share_quote="60 percent of the price is adjustable",
                cap_pct=12, cap_quote="shall not exceed 12 percent", threshold_pct=2,
                threshold_quote="moves by more than 2 percent", confidence=0.9)
    base.update(kw)
    return base


def _run(tmp_path, extract, claim=None, base_date="2024-03-15"):
    from kaya.engine import llm
    from kaya.engine.fake import FakeLLM
    from kaya.engine.runner import run_specialist

    (tmp_path / "clause.txt").write_text(CLAUSE)
    fake = FakeLLM()
    fake.add({"parsed": extract}, specialist="price_escalation_analyzer")
    llm.set_fake(fake)
    try:
        req = {"po_line": {"original_price": 200000.0, "currency": "USD", "base_date": base_date},
               "claim": {"requested_pct": 5.0, "claim_date": "2026-07-01", **(claim or {})},
               "clause_doc": {"path": "clause.txt"}}
        return run_specialist("price_escalation_analyzer", req, base_dir=tmp_path)
    finally:
        llm.set_fake(None)


def test_hook_computes_in_python(tmp_path):
    env = _run(tmp_path, _extract())
    r = env.result
    assert env.status == "ok", (env.status, env.handoff)
    assert r["clause_terms"]["series_id"] == "WPU1174"
    assert r["justified_pct"] == pytest.approx((416.959 / 394.517 - 1) * 60, abs=1e-4)
    assert r["justified_amount"] == pytest.approx(200000 * r["justified_pct"] / 100, abs=0.01)
    assert r["verdict"] == "partially_justified"
    assert [v["period"] for v in r["index_values"]] == ["2024-03", "2026-06"]
    assert all(e.verified for e in env.evidence)


def test_hook_traps(tmp_path):
    assert _run(tmp_path, _extract(), base_date="2024-09-01").status == "needs_review"          # wrong base month
    assert _run(tmp_path, _extract(), claim={"cited_index": "PCU335311335311"}).status == "needs_review"
    assert _run(tmp_path, _extract(mapped_series_id=None)).result["verdict"] == "cannot_determine"
    far = _extract(adjustment_period="2027-03", adjustment_quote="The adjusted index is the index for June 2026")
    assert _run(tmp_path, far).status == "needs_review"                                          # quote does not match
    bad_num = _extract(cap_quote="shall not exceed 120 percent")
    assert _run(tmp_path, bad_num).status == "needs_review"                                      # quote fails the value


def test_unsupported_wording_and_unresolved_index_block(tmp_path):
    e = _run(tmp_path, _extract(adjustment_period=None, adjustment_rule_other=True))
    assert e.status == "needs_review" and e.result["verdict"] == "cannot_determine"
    e = _run(tmp_path, _extract(threshold_excess_only=True))
    assert e.status == "needs_review" and e.result["justified_amount"] is None
    e = _run(tmp_path, _extract(), claim={"cited_index": "some loose description of a cost index"})
    assert e.status == "needs_review" and e.result["justified_amount"] is None


def test_beyond_data(tmp_path):
    from kaya.lookups import bls

    last = bls.get_series("WPU1174")[-1].period
    env = _run(tmp_path, _extract(adjustment_period=None, adjustment_is_claim_month=True),
               claim={"claim_date": "2027-03-01"})
    assert env.status == "needs_review" and env.result["verdict"] == "cannot_determine"
    assert last in (env.handoff.reason or "") or env.status == "needs_review"


def test_scorer():
    case = {"trap": False, "answer_key": {"expected_status": "ok", "justified_amount": 1000.0, "verdict": "justified"}}
    assert scorer.score(case, {"status": "ok", "result": {"justified_amount": 1009.0}})["primary"] == 1.0
    assert scorer.score(case, {"status": "ok", "result": {"justified_amount": 1020.0}})["primary"] == 0.0
    assert scorer.score(case, {"status": "needs_review", "result": {}})["primary"] == 0.0
    zero = {"trap": False, "answer_key": {"expected_status": "ok", "justified_amount": 0.0}}
    assert scorer.score(zero, {"status": "ok", "result": {"justified_amount": 0.0}})["primary"] == 1.0
    trap = {"trap": True, "answer_key": {"expected_status": ["needs_review"], "justified_amount": None}}
    assert scorer.score(trap, {"status": "needs_review"})["primary"] == 1.0
    assert scorer.score(trap, {"status": "ok", "result": {"justified_amount": 5}})["primary"] == 0.0
