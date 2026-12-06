"""Offline tests for #6: name/domain helpers, de-duplication, ranking and scorer (web tools are never called)."""
from __future__ import annotations

from types import SimpleNamespace

from evals.scorers import vendor_discovery as scorer
from kaya.specialists.vendor_discovery import core
from kaya.specialists.vendor_discovery.core import Candidate


def test_name_in_text_whole_words_and_suffix():
    assert core.name_in_text("Acme Power, Inc.", "Contact ACME Power for quotes.")
    assert not core.name_in_text("Acme", "Acmehouse builds things")
    assert not core.name_in_text("Ab", "Ab is here")


def test_domain_of():
    assert core.domain_of("https://www.sales.example.com/a?b=1") == "example.com"
    assert core.domain_of("http://example.co.uk") == "example.co.uk"
    assert core.domain_of("not a url") is None and core.domain_of(None) is None


def test_dedupe_by_domain_and_exclude():
    a = Candidate("Acme Power", "https://acme.example.com", None, "r", ["E1"], mentions=1)
    b = Candidate("Acme Power Inc", "https://www.acme.example.com/x", "Ohio", "r", ["E2"], mentions=3)
    c = Candidate("Beta Gear", "https://beta.example.org", "Texas", "r", ["E3"])
    d = Candidate("Other Co", "https://other.example.net", None, "r", ["E4"])
    out = core.dedupe([a, b, c, d], exclude=["other co."])
    assert [x.name for x in out] == ["Acme Power", "Beta Gear"]
    assert out[0].evidence_ids == ["E1", "E2"] and out[0].mentions == 3 and out[0].location == "Ohio"


def test_rank_orders_and_caps():
    cs = [Candidate("A", None, None, "", mentions=1), Candidate("B", None, "X", "", mentions=2),
          Candidate("C", None, None, "", mentions=2, relevance=0.9)]
    assert [c.name for c in core.rank(cs, 2)] == ["B", "C"]


def _env(vendors, evidence, status="ok", reason=None):
    return {"status": status, "result": {"vendors": vendors}, "evidence": evidence,
            "handoff": {"needed": status != "ok", "reason": reason}}


EV = [{"id": "E1", "source_id": "url_abc", "quote": "Acme Power builds transformers", "verified": True}]
CASE = {"trap": False, "answer_key": {"expected_status": ["ok"], "rubric": "r", "category": "c", "region": "x"}}


def fake_judge(rubric, key, out):
    return SimpleNamespace(score=0.8, rationale="fine")


def test_scorer_verifiable_and_judged():
    ok = _env([{"name": "Acme Power", "evidence_ids": ["E1"]}], EV)
    out = scorer.score(CASE, ok, judge_fn=fake_judge, snapshot_fn=lambda s: "")
    assert out["primary"] == 0.8 and out["metrics"]["verifiable_rate"] == 1.0 and out["passed"]


def test_scorer_unverifiable_vendor_zeroes_primary():
    bad = _env([{"name": "Acme Power", "evidence_ids": ["E1"]}, {"name": "Ghost Corp", "evidence_ids": ["E1"]}], EV)
    out = scorer.score(CASE, bad, judge_fn=fake_judge, snapshot_fn=lambda s: "")
    assert out["primary"] == 0.0 and out["metrics"]["verifiable_rate"] == 0.5


def test_scorer_capability_skip_and_trap():
    skip = _env([], [], "needs_review", "web search unavailable")
    out = scorer.score(CASE, skip, judge_fn=fake_judge)
    assert out["metrics"]["skipped"] and out["primary"] is None
    trap = {"trap": True, "answer_key": {"expected_status": ["needs_review", "not_found"]}}
    assert scorer.score(trap, _env([], [], "not_found", "none"))["primary"] == 1.0
    assert scorer.score(trap, _env([{"name": "Ghost", "evidence_ids": []}], [], "ok"))["primary"] == 0.0


def test_region_rank_boost():
    assert core.in_region("plant in Roanoke, Virginia", "United States, Southeast") is False
    assert core.in_region("fabricator in Georgia", "Georgia")
    assert not core.in_region("Texas plant", "Pacific Northwest")
    a = Candidate("A", None, "X", "", mentions=3)
    b = Candidate("B", None, "Y", "", mentions=1, region_hit=True)
    assert [c.name for c in core.rank([a, b], 2)] == ["B", "A"]


def test_surface_name_is_verbatim_substring():
    q = "Since 1947, Steel, LLC has a proven track record in Scottdale, GA."
    assert core.surface_name("Steel LLC", q) == "Steel, LLC"
    assert core.surface_name("Steel", q) == "Steel, LLC"
    assert core.surface_name("ACME Power Inc.", "Contact Acme   Power for quotes.") == "Acme   Power"
    assert core.surface_name("Zed Corp", q) is None
