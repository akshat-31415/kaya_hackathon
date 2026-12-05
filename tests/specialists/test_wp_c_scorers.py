"""Scorers of WP-C: a perfect envelope scores 1, a needs_review on a non-trap scores 0, traps need a refusal."""
import importlib
import json
from pathlib import Path

DEV = Path(__file__).resolve().parents[2] / "evals" / "dev"


def _cases(spec):
    return [json.loads(p.read_text()) for p in sorted((DEV / spec).glob("*/case.json"))]


def test_lead_time_scorer():
    sc = importlib.import_module("evals.scorers.lead_time_predictor")
    for case in _cases("lead_time_predictor"):
        k = case["answer_key"]
        if k["expected_status"] == "ok":
            pub = k["published_value_weeks"]
            good = {"status": "ok", "result": {"p10_weeks": pub - 1, "p50_weeks": pub + 2, "p90_weeks": pub + 5}}
            assert sc.score(case, good)["primary"] == 1.0
            assert sc.score(case, {"status": "needs_review", "result": None})["primary"] == 0.0
            miss = {"status": "ok", "result": {"p10_weeks": pub + 1, "p50_weeks": pub + 2, "p90_weeks": pub + 5}}
            assert sc.score(case, miss)["primary"] == 0.0
        else:
            assert sc.score(case, {"status": "needs_review", "result": None})["primary"] == 1.0
            assert sc.score(case, {"status": "ok", "result": {}})["primary"] == 0.0


def test_schedule_scorer():
    sc = importlib.import_module("evals.scorers.schedule_delivery_risk")
    for case in _cases("schedule_delivery_risk"):
        k = case["answer_key"]
        if k["expected_status"] != "ok":
            assert sc.score(case, {"status": "needs_review"})["primary"] == 1.0
            continue
        res = {"at_risk": [{"item_key": i, "rank": n + 1} for n, i in enumerate(k["critical_items"])],
               "milestone_impacts": [{"activity_id": a, "impact_days": v} for a, v in k["milestone_impacts"].items()]}
        s = sc.score(case, {"status": "ok", "result": res})
        assert s["primary"] == 1.0 and s["metrics"]["milestone_exact"] == 1.0
        assert sc.score(case, {"status": "needs_review", "result": None})["primary"] == 0.0


def test_log_scorer():
    sc = importlib.import_module("evals.scorers.procurement_log_builder")
    for case in _cases("procurement_log_builder"):
        k = case["answer_key"]
        if k["expected_status"] != "ok":
            assert sc.score(case, {"status": "needs_review"})["primary"] == 1.0
            continue
        res = {"log": [{"item_key": i, **v} for i, v in k["log"].items()]}
        assert sc.score(case, {"status": "ok", "result": res})["primary"] == 1.0
        assert sc.score(case, {"status": "needs_review", "result": None})["primary"] == 0.0


def test_scorers_accept_ok_or_needs_review_keys():
    case = {"answer_key": {"expected_status": ["ok", "needs_review"], "published_value_weeks": 50.0}}
    lt = importlib.import_module("evals.scorers.lead_time_predictor")
    assert lt.score(case, {"status": "needs_review", "result": None})["primary"] == 0.0
    assert lt.score(case, {"status": "ok", "result": {"p10_weeks": 40, "p50_weeks": 50, "p90_weeks": 60}})["primary"] == 1.0
    sd = importlib.import_module("evals.scorers.procurement_log_builder")
    case2 = {"answer_key": {"expected_status": ["ok", "needs_review"], "log": {}}}
    assert sd.score(case2, {"status": "needs_review"})["primary"] == 1.0
