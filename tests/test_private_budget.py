"""Private profile: per-run call budget, model id from capabilities, Ollama counters, no cloud failover."""
from __future__ import annotations

import pytest

from kaya.engine import config, llm
from kaya.engine.context import PrivateCallBudgetExceeded, RunContext
from kaya.engine.llm import LLMResponse, CallUsage


class _Spec:
    id = "x"
    timeout_s = 60
    model_role = "main"
    effort = "low"
    max_tokens = 100


def _ctx(monkeypatch, profile: str) -> RunContext:
    monkeypatch.setenv("KAYA_PROFILE", profile)
    return RunContext(_Spec(), "run-test", None)


def test_budget_blocks_third_private_call(monkeypatch):
    def fake_complete(*a, **k):
        return LLMResponse(message={"role": "assistant", "content": "{}"}, parsed=None, finish_reason="stop",
                           usage=CallUsage(profile="private", provider="ollama", model="m", effort="none"))

    monkeypatch.setattr("kaya.engine.context.complete", fake_complete)
    ctx = _ctx(monkeypatch, "private")
    ctx.llm([{"role": "user", "content": "a"}])
    ctx.llm([{"role": "user", "content": "b"}])
    with pytest.raises(PrivateCallBudgetExceeded):
        ctx.llm([{"role": "user", "content": "c"}])


def test_cloud_has_no_call_budget(monkeypatch):
    monkeypatch.setattr("kaya.engine.context.complete", lambda *a, **k: LLMResponse(
        message={"role": "assistant", "content": "{}"}, parsed=None, finish_reason="stop",
        usage=CallUsage(profile="cloud", provider="p", model="m", effort="low")))
    ctx = _ctx(monkeypatch, "cloud")
    for _ in range(4):
        ctx.llm([{"role": "user", "content": "a"}])


def test_private_run_timeout_floor(monkeypatch):
    ctx = _ctx(monkeypatch, "private")
    assert ctx.deadline - ctx.started >= float(config.settings()["private"]["run_timeout_s"]) - 1


def test_private_chain_is_only_the_local_model(monkeypatch):
    monkeypatch.setenv("KAYA_PROFILE", "private")
    assert [e["provider"] for e in llm.provider_chain("main", 100)] == ["ollama"]


def test_private_model_id_comes_from_capabilities(monkeypatch):
    monkeypatch.delenv("KAYA_MODEL_PRIVATE_OVERRIDE", raising=False)
    monkeypatch.delenv("KAYA_MODEL_PRIVATE", raising=False)
    caps = {"profiles": {"private": {"roles": {"main": {"model": "some-local-model"}}}}}
    monkeypatch.setattr(config, "capabilities", lambda: caps)
    assert llm.private_entry()["model"] == "some-local-model"
    monkeypatch.setattr(config, "capabilities", lambda: {})
    assert llm.private_entry()["model"] == llm.DEFAULT_PRIVATE_ALIAS
