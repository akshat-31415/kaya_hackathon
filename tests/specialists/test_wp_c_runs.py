"""End-to-end runs of the three WP-C specialists through the engine with the FakeLLM (offline, no real model).

Skipped when the engine is not present (before G1)."""
import json
import os
from pathlib import Path

import pytest

pytest.importorskip("kaya.engine.runner")
os.environ.setdefault("KAYA_OFFLINE", "1")

from kaya.engine import llm  # noqa: E402
from kaya.engine.fake import FakeLLM  # noqa: E402
from kaya.engine.runner import run_specialist  # noqa: E402

DEV = Path(__file__).resolve().parents[2] / "evals" / "dev"


def _case(spec: str, cid: str):
    d = DEV / spec / cid
    return json.loads((d / "case.json").read_text()), d


@pytest.fixture
def fake(monkeypatch):
    f = FakeLLM()
    llm.set_fake(f)
    yield f
    llm.set_fake(None)


def _scorer(spec):
    import importlib
    return importlib.import_module(f"evals.scorers.{spec}")


def _run(spec, cid, monkeypatch):
    case, d = _case(spec, cid)
    for k, v in (case.get("eval_env") or {}).items():
        monkeypatch.setenv(k, v)
    env = run_specialist(spec, case["input"], base_dir=d)
    return case, env.model_dump(mode="json")


def test_lead_time_cases(fake, monkeypatch):
    fake.add({"parsed": {"category": "none", "reason": "unknown"}}, specialist="lead_time_predictor")
    for cid in ("lt_dev_001", "lt_dev_002", "lt_dev_003", "lt_dev_004", "lt_dev_005"):
        case, env = _run("lead_time_predictor", cid, monkeypatch)
        s = _scorer("lead_time_predictor").score(case, env)
        assert s["primary"] == 1.0, (cid, env["status"], env["result"], s)
        monkeypatch.delenv("KAYA_LEADTIME_EXCLUDE_URLS", raising=False)
        if env["status"] == "ok":
            assert env["evidence"] and all(e["verified"] for e in env["evidence"])


def test_schedule_cases(fake, monkeypatch):
    def actions(messages):
        keys = [ln.split("item_key=")[1].split(";")[0] for m in messages for ln in str(m.get("content", "")).split("\n")
                if "item_key=" in ln]
        return {"parsed": {"items": [{"item_key": k, "actions": ["Ask the vendor for a firm ship date", "Invent 99 days"]}
                                     for k in keys]}}
    fake.add({"parsed": {"items": []}}, specialist="schedule_delivery_risk")
    fake.rules[0]["response"] = actions
    for cid in ("sd_dev_001", "sd_dev_002", "sd_dev_003", "sd_dev_004", "sd_dev_005"):
        case, env = _run("schedule_delivery_risk", cid, monkeypatch)
        s = _scorer("schedule_delivery_risk").score(case, env)
        assert s["primary"] == 1.0, (cid, env["status"], s)
        if env["status"] == "ok":
            assert s["metrics"]["milestone_exact"] == 1.0
            acts = env["result"]["at_risk"][0]["actions"]
            assert acts == ["Ask the vendor for a firm ship date"]  # the invented number was dropped
            assert all(e["verified"] for e in env["evidence"])


def test_log_cases(fake, monkeypatch):
    fake.add({"parsed": {"items": []}}, specialist="procurement_log_builder")
    for cid in ("plb_dev_001", "plb_dev_002", "plb_dev_003"):
        case, env = _run("procurement_log_builder", cid, monkeypatch)
        s = _scorer("procurement_log_builder").score(case, env)
        assert s["primary"] == 1.0, (cid, env["status"], env["result"], s)
