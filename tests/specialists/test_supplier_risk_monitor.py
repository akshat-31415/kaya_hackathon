"""Offline tests for #30: alert acceptance rules and scorer."""
from __future__ import annotations

from evals.scorers import supplier_risk_monitor as scorer
from kaya.specialists.supplier_risk_monitor import core

PAGE = "Posted 2026. Acme Power Ltd announced on 5 June that its Ohio plant is closed after a fire at the facility."
QUOTE = "Acme Power Ltd announced on 5 June that its Ohio plant is closed"


def test_accept_alert_ok():
    assert core.accept_alert("Acme Power Ltd", "2026-06-05", "2026-01-01", QUOTE, PAGE) == (True, "")


def test_reject_reasons():
    assert not core.accept_alert("Zed Corp", "2026-06-05", "2026-01-01", QUOTE, PAGE)[0]          # vendor not on page
    assert not core.accept_alert("Acme Power Ltd", "2026-06-05", "2026-01-01", "made up sentence here that is long", PAGE)[0]
    assert not core.accept_alert("Acme Power Ltd", "2025-06-05", "2026-01-01", QUOTE, PAGE)[0]    # before since
    assert not core.accept_alert("Acme Power Ltd", "2027-06-05", "2026-01-01", QUOTE, PAGE)[0]    # year not on the page
    assert not core.accept_alert("Acme Power Ltd", None, "2026-01-01", QUOTE, PAGE)[0]            # no date
    assert not core.accept_alert("Acme Power Ltd", "2026-06-05", "2026-01-01", "the plant is closed after a fire", PAGE)[0]


def test_scorer():
    case = {"answer_key": {"expected_status": ["ok", "not_found"], "no_alerts_for": ["Fictional One"]}}
    assert scorer.score(case, {"status": "not_found", "result": {"alerts": []}})["primary"] == 1.0
    bad = {"status": "ok", "result": {"alerts": [{"vendor": "fictional one", "url": "u", "evidence_id": "E1"}]}}
    assert scorer.score(case, bad)["primary"] == 0.0
    no_url = {"status": "ok", "result": {"alerts": [{"vendor": "Real Co", "url": "", "evidence_id": None}]}}
    assert scorer.score(case, no_url)["primary"] == 0.0
