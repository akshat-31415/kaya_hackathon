"""End-to-end offline runs of the four WP-D specialists: FakeLLM, mocked web pages, repository list files."""
from __future__ import annotations

import pytest
from webmock import pages_gather

from kaya.engine.runner import run_specialist

PAGE = ("Home | Northwind Switchgear Works\nNorthwind Switchgear Works manufactures medium-voltage switchgear at its "
        "plant in Austin, Texas, and ships to utilities across the state.\nContact sales for quotes.")
QUOTE = "Northwind Switchgear Works manufactures medium-voltage switchgear at its plant in Austin, Texas"


def _patch_gather(monkeypatch, pages, errors=None):
    g = pages_gather(pages, errors)
    for mod in ("vendor_discovery", "vendor_prequalification", "supplier_risk_monitor"):
        monkeypatch.setattr(f"kaya.specialists.{mod}.hooks.web.gather", g, raising=False)


# ---------------------------------------------------------------- #8

def test_screen_exact_listed_name_and_clean_name(state_dir):
    env = run_specialist("sanctions_debarment_screen", {"names": ["AEROCARIBBEAN AIRLINES", "Quillfeather Gadgets"]})
    assert env.status == "ok", (env.handoff, env.warnings)
    assert any(m["matched_name"] == "AEROCARIBBEAN AIRLINES" and m["score"] >= 95 for m in env.result["matches"])
    assert env.result["clear"] == ["Quillfeather Gadgets"]
    assert env.usage.llm_calls == 0                       # no borderline score: the model is never called
    assert env.evidence and all(e.verified for e in env.evidence), env.warnings


def test_screen_all_clean_is_not_found(state_dir):
    env = run_specialist("sanctions_debarment_screen", {"names": ["Quillfeather Gadgets", "Zorbex Plumbing Supply"]})
    assert env.status == "not_found" and env.result["matches"] == [] and len(env.result["clear"]) == 2


# ---------------------------------------------------------------- #7

def test_prequal_strong_match_fails(state_dir, monkeypatch):
    _patch_gather(monkeypatch, [])
    env = run_specialist("vendor_prequalification", {"vendor": {"name": "AEROCARIBBEAN AIRLINES"},
                                                     "checks": ["sanctions", "debarment"]})
    assert env.result["overall"] == "fail"
    rows = {r["check"]: r for r in env.result["scorecard"]}
    assert rows["sanctions"]["outcome"] == "fail" and rows["debarment"]["outcome"] == "pass"
    assert env.status == "ok" and all(e.verified for e in env.evidence)


def test_prequal_fictional_never_passes(state_dir, monkeypatch):
    _patch_gather(monkeypatch, [("https://example.test/a", "Unrelated", "A page about gardening and tea " * 20)])
    env = run_specialist("vendor_prequalification", {"vendor": {"name": "Quillfeather Gadgets"}})
    rows = {r["check"]: r["outcome"] for r in env.result["scorecard"]}
    assert rows["safety"] == "not_run" and rows["license"] == "not_run" and rows["adverse_news"] == "not_run"
    assert env.status == "needs_review" and env.result["overall"] != "pass"


def test_prequal_adverse_news_quote_verified(state_dir, monkeypatch, fake_llm):
    page = "Northwind Switchgear Works was sued in 2025 over a delivery dispute, the court filing says. " * 2
    _patch_gather(monkeypatch, [("https://example.test/news", "News", page)])
    quote = "Northwind Switchgear Works was sued in 2025 over a delivery dispute"
    fake_llm.add({"parsed": {"items": [
        {"page_index": 0, "topic": "safety_violation", "summary": "sued over a delivery dispute", "quote": quote},
        {"page_index": 0, "topic": "fraud", "summary": "made up", "quote": "Northwind Switchgear Works committed fraud"},
    ]}}, specialist="vendor_prequalification", result_model="AdverseItems")
    env = run_specialist("vendor_prequalification", {"vendor": {"name": "Northwind Switchgear Works"},
                                                     "checks": ["adverse_news"]})
    row = env.result["scorecard"][0]
    assert row["outcome"] == "flag" and len(row["evidence_ids"]) == 1       # the invented quote is dropped
    assert env.result["overall"] == "flag" and all(e.verified for e in env.evidence)


def test_prequal_routine_lawsuit_does_not_flag(state_dir, monkeypatch, fake_llm):
    page = "Northwind Switchgear Works was sued in 2025 over a delivery dispute, the court filing says. " * 2
    _patch_gather(monkeypatch, [("https://example.test/news", "News", page)])
    fake_llm.add({"parsed": {"items": [{"page_index": 0, "topic": "lawsuit", "summary": "sued",
                                        "quote": "Northwind Switchgear Works was sued in 2025 over a delivery dispute"}]}},
                 specialist="vendor_prequalification", result_model="AdverseItems")
    env = run_specialist("vendor_prequalification", {"vendor": {"name": "Northwind Switchgear Works"},
                                                     "checks": ["adverse_news"]})
    row = env.result["scorecard"][0]
    assert row["outcome"] == "pass" and "routine" in row["detail"] and row["evidence_ids"]


# ---------------------------------------------------------------- #6

def test_discovery_keeps_only_verifiable_vendors(state_dir, monkeypatch, fake_llm):
    _patch_gather(monkeypatch, [("https://northwind.example.test/about", "About", PAGE)])
    fake_llm.add({"parsed": {"vendors": [
        {"page_index": 0, "name": "Northwind Switchgear Works", "website": None, "location": "Austin, Texas",
         "meets_need": "yes", "relevance_reason": "builds switchgear in Texas", "quote": QUOTE, "relevance": 0.9},
        {"page_index": 0, "name": "Ghost Electric Inc", "website": None, "location": "Dallas, Texas",
         "meets_need": "yes", "relevance_reason": "invented", "quote": "Ghost Electric Inc builds switchgear in Dallas",
         "relevance": 0.9},
        {"page_index": 0, "name": "Northwind Switchgear Works", "website": None, "location": None,
         "meets_need": "no", "relevance_reason": "x", "quote": QUOTE, "relevance": 0.1},
    ]}}, specialist="vendor_discovery", result_model="Proposals")
    env = run_specialist("vendor_discovery", {"need": "switchgear manufacturer", "category": "switchgear",
                                               "region": "Texas", "k": 5})
    names = [v["name"] for v in env.result["vendors"]]
    assert names == ["Northwind Switchgear Works"], (names, env.warnings)
    assert env.evidence and all(e.verified for e in env.evidence)
    assert any("Ghost Electric" in w for w in env.warnings)


def test_discovery_impossible_need_not_found(state_dir, monkeypatch, fake_llm):
    _patch_gather(monkeypatch, [("https://example.test/p", "P", PAGE)])
    fake_llm.add({"parsed": {"vendors": []}}, specialist="vendor_discovery", result_model="Proposals")
    env = run_specialist("vendor_discovery", {"need": "impossible thing", "category": "x", "region": "y"})
    assert env.status == "not_found" and env.result["vendors"] == []


def test_discovery_web_unavailable_needs_review(state_dir, monkeypatch):
    _patch_gather(monkeypatch, [], ["search failed (OfflineMode: x)"])
    env = run_specialist("vendor_discovery", {"need": "n", "category": "c", "region": "r"})
    assert env.status == "needs_review" and "web search unavailable" in env.handoff.reason


# ---------------------------------------------------------------- #30

def test_monitor_fictional_vendor_no_alerts(state_dir, monkeypatch):
    _patch_gather(monkeypatch, [("https://example.test/a", "Other", "News about someone else entirely. " * 10)])
    env = run_specialist("supplier_risk_monitor", {"vendors": ["Quillfeather Gadgets"], "since": "2026-01-01"})
    assert env.status == "not_found" and env.result["alerts"] == []


def test_monitor_verified_alert_only(state_dir, monkeypatch, fake_llm):
    page = ("Published 2026-06-10. Northwind Switchgear Works said its Austin plant is shut after a fire, "
            "and deliveries are delayed.")
    _patch_gather(monkeypatch, [("https://example.test/n", "N", page)])
    quote = "Northwind Switchgear Works said its Austin plant is shut after a fire"
    fake_llm.add({"parsed": {"events": [
        {"vendor": "Northwind Switchgear Works", "page_index": 0, "event_type": "plant_outage", "date": "2026-06-10",
         "summary": "plant shut after a fire", "quote": quote},
        {"vendor": "Northwind Switchgear Works", "page_index": 0, "event_type": "strike", "date": "2026-06-11",
         "summary": "made up", "quote": "Northwind Switchgear Works workers walked out on strike last week"},
        {"vendor": "Northwind Switchgear Works", "page_index": 0, "event_type": "recall", "date": "2024-01-01",
         "summary": "too old", "quote": quote},
    ]}}, specialist="supplier_risk_monitor", result_model="Events")
    env = run_specialist("supplier_risk_monitor", {"vendors": ["Northwind Switchgear Works"], "since": "2026-01-01"})
    assert [a["event_type"] for a in env.result["alerts"]] == ["plant_outage"], env.warnings
    assert env.result["alerts"][0]["url"] == "https://example.test/n" and all(e.verified for e in env.evidence)


# ---------------------------------------------------------------- #8 borderline adjudication

BORDERLINE_NAME = "Xaimen Skyvrese Technology Co., Ltd."     # a seeded double typo of a listed entity (score 85-95)


@pytest.mark.parametrize("verdict,status,n_matches", [("same", "ok", 1), ("different", "not_found", 0),
                                                      ("unclear", "needs_review", 1)])
def test_screen_borderline_goes_to_light_model(state_dir, fake_llm, verdict, status, n_matches):
    fake_llm.add({"parsed": {"verdicts": [{"index": 0, "verdict": verdict, "reason": "r"}]}},
                 specialist="sanctions_debarment_screen", result_model="Verdicts")
    env = run_specialist("sanctions_debarment_screen", {"names": [BORDERLINE_NAME]})
    assert env.status == status, (env.status, env.handoff, env.warnings)
    assert len(env.result["matches"]) == n_matches
    assert env.usage.llm_calls == 1
