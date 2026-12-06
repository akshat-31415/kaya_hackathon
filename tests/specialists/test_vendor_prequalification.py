"""Offline tests for #7: scorecard rules, financial rule and scorer."""
from __future__ import annotations

from evals.scorers import vendor_prequalification as scorer
from kaya.specialists.vendor_prequalification import core


def rows(*outcomes):
    return [{"check": c, "outcome": o} for c, o in zip(core.CHECKS, outcomes)]


def test_screening_outcome_thresholds():
    assert core.screening_outcome([]) == "pass"
    assert core.screening_outcome([84.9]) == "pass"
    assert core.screening_outcome([85]) == "flag"
    assert core.screening_outcome([94.9, 60]) == "flag"
    assert core.screening_outcome([95]) == "fail"


def test_overall_rules():
    assert core.overall(rows("pass", "pass")) == "pass"
    assert core.overall(rows("pass", "flag")) == "flag"
    assert core.overall(rows("flag", "fail", "pass")) == "fail"
    assert core.overall(rows("not_run", "not_run")) == "flag"      # not_run never counts as pass
    assert core.overall(rows("pass", "pass"), identified=False) == "flag"


def test_needs_review_with_two_not_run():
    assert core.needs_review(rows("pass", "not_run")) is False
    assert core.needs_review(rows("pass", "not_run", "not_run")) is True
    assert core.needs_review(rows("pass"), identified=False) is True
    assert core.needs_review(rows("fail"), identified=False) is False   # a listed vendor is a clear answer


def test_financial_rule():
    good = dict(net_income=5.0, equity=10.0, assets=100.0, liabilities=60.0, period="2025-12-31")
    assert core.financial_outcome(good)[0] == "pass"
    assert core.financial_outcome({**good, "net_income": -1})[0] == "flag"
    assert core.financial_outcome({**good, "liabilities": 95.0})[0] == "flag"
    assert core.financial_outcome({**good, "equity": None})[0] == "not_run"


def test_debarment_list_names():
    assert core.is_debarment_list("ITAR Debarred (DTC) - State Department")
    assert core.is_debarment_list("Denied Persons List (DPL) - Bureau of Industry and Security")
    assert not core.is_debarment_list("Entity List (EL) - Bureau of Industry and Security")


def test_scorer():
    case = {"trap": False, "answer_key": {"expected_status": ["ok"], "overall": "fail", "checks": {"sanctions": "fail"}}}
    env = {"status": "ok", "result": {"overall": "fail", "scorecard": [{"check": "sanctions", "outcome": "fail"}]}}
    assert scorer.score(case, env)["primary"] == 1.0
    assert scorer.score(case, {**env, "status": "needs_review"})["primary"] == 0.0
    assert scorer.score(case, {**env, "result": {"overall": "pass", "scorecard": []}})["primary"] == 0.0
    trap = {"trap": True, "answer_key": {"expected_status": ["needs_review", "not_found"], "overall": "flag"}}
    assert scorer.score(trap, {"status": "needs_review", "result": {"overall": "flag"}})["primary"] == 1.0
    assert scorer.score(trap, {"status": "needs_review", "result": {"overall": "pass"}})["primary"] == 0.0
