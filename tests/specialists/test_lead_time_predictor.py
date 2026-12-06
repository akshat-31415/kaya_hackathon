"""Offline tests for the #5 range construction."""
from types import SimpleNamespace as NS

from kaya.specialists.lead_time_predictor import core


def row(cat, low=None, mid=None, high=None, as_of="2025-Q2", kind="survey_average"):
    return NS(category=cat, low_weeks=low, mid_weeks=mid, high_weeks=high, as_of=as_of, kind=kind, source_url="u")


def test_family_keywords():
    assert core.family_of("gsu_transformer") == "transformer"
    assert core.family_of("power_systems_and_switchgear_industry_norm") == "switchgear"
    assert core.family_of("quantum busbar") is None
    assert core.family_of(None) is None


def test_fewer_than_two_rows_is_none():
    assert core.build_range([row("switchgear", mid=44)]) is None
    assert core.build_range([]) is None


def test_agreeing_sources_not_widened():
    r = core.build_range([row("switchgear", mid=44), row("switchgear", mid=46)])
    assert (r.p10, r.p50, r.p90, r.widened) == (44.0, 45.0, 46.0, False)


def test_disagreeing_sources_widen_15_percent():
    r = core.build_range([row("switchgear", mid=40), row("switchgear", low=70, high=90, kind="range")])
    assert r.widened and r.p50 == 40.0
    assert r.p10 == 34.0 and r.p90 == 103.5


def test_p50_uses_latest_survey_only():
    r = core.build_range([row("transformer", mid=50, as_of="2021"), row("transformer", mid=120, as_of="2024"),
                          row("transformer", mid=128, as_of="2025-Q2")])
    assert r.p50 == 128.0 and r.as_of == "2025-Q2"


def test_no_survey_uses_median_of_centers():
    r = core.build_range([row("generator", low=50, high=60, kind="vendor_claim"), row("generator", mid=104.3, kind="anecdote")])
    assert r.p50 == 79.7 and r.widened  # (55 + 104.3) / 2 = 79.65


def test_outcome_statuses():
    from kaya.specialists.lead_time_predictor import logic
    rows = [NS(row=1, category="switchgear", low_weeks=None, mid_weeks=44.0, high_weeks=None, as_of="2025-Q2",
               kind="survey_average", source_url="u1", quote="q1"),
            NS(row=2, category="power_systems_and_switchgear_industry_norm", low_weeks=70.0, mid_weeks=None,
               high_weeks=90.0, as_of="2025-04-10", kind="range", source_url="u2", quote="q2"),
            NS(row=3, category="generator", low_weeks=None, mid_weeks=100.0, high_weeks=None, as_of="2026-10-15",
               kind="anecdote", source_url="u3", quote="q3")]
    ok = logic.compute({"item": {"description": "a lineup"}, "category": "switchgear"}, rows, None)
    assert ok.status == "ok" and ok.result["p10_weeks"] <= 44.0 <= ok.result["p90_weeks"] and len(ok.evidence) == 2
    assert logic.compute({"item": {"description": "x"}}, rows, "generator").status == "needs_review"
    assert logic.compute({"item": {"description": "quantum busbar"}}, rows, None).status == "not_found"
    assert logic.compute({"item": {"description": "quantum busbar"}}, rows, "none").status == "not_found"


def test_stale_rows_are_ignored():
    r = core.build_range([row("transformer", mid=50, as_of="2021"), row("transformer", mid=120, as_of="2024"),
                          row("transformer", mid=128, as_of="2025-Q2")])
    assert r.p10 == 120.0 and len(r.rows) == 2
