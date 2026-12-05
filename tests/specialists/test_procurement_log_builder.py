"""Offline tests for the #4 date math."""
from kaya.specialists.procurement_log_builder import core


def test_order_by_subtracts_lead_review_shipping():
    # 10 weeks = 70 days, + 14 + 14 = 98 days before 2026-06-01
    assert core.order_by("2026-06-01", 10, 14, 14) == "2026-02-23"


def test_weeks_round_half_up():
    assert core.weeks_to_days(10.5) == 74 and core.weeks_to_days(0.1) == 1


def test_status_and_long_lead():
    e = core.build_entry("k", "2026-06-01", 10, 20, 14, 14, "2026-03-01")
    assert e["order_by_p50"] == "2026-02-23" and e["status"] == "late" and e["days_of_float_today"] == -6
    assert not e["long_lead"]
    e = core.build_entry("k", "2027-06-01", 40, 60, 14, 14, "2026-12-05")
    assert e["long_lead"] and e["status"] in {"on_track", "at_risk", "late"}


def test_status_at_risk_when_only_p90_passed():
    assert core.status_for("2026-04-01", "2026-02-01", "2026-03-01") == "at_risk"
    assert core.status_for("2026-04-01", "2026-03-15", "2026-03-01") == "on_track"
