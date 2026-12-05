"""Engine core: config, cache, ledger/limiter/circuit, schema flattening, LLM failover (all offline)."""
from __future__ import annotations

import json
import time

import pytest
from pydantic import BaseModel

from kaya.engine import cache, config, ledger, llm
from kaya.engine.jsonschema import flatten, strip_json


def test_config_paths(state_dir):
    assert config.runs_dir() == state_dir / "runs"
    assert config.cache_dir() == state_dir / "cache"
    assert (config.repo_root() / "kaya").is_dir()
    assert config.home().is_dir()
    assert config.profile() == "cloud"
    assert config.offline()


def test_cache_roundtrip_and_key(state_dir):
    k1 = cache.make_key(provider="p", model="m", messages=[{"role": "user", "content": "x"}])
    k2 = cache.make_key(model="m", provider="p", messages=[{"role": "user", "content": "x"}])
    assert k1 == k2 and len(k1) == 64
    assert cache.get(k1) is None
    cache.put(k1, {"a": 1})
    assert cache.get(k1) == {"a": 1}


def test_quota_day_starts_at_08_utc():
    base = time.mktime(time.strptime("2026-12-06 07:59:00", "%Y-%m-%d %H:%M:%S")) - time.timezone
    assert ledger.quota_day(base) == "2026-12-05"
    assert ledger.quota_day(base + 120) == "2026-12-06"


def test_limiter_counts_and_tag_cap(state_dir, monkeypatch):
    entry = {"provider": "gemini", "model": "m-test", "rpm": 100, "rpd": 3}
    monkeypatch.setenv("KAYA_TAG_MAX_REQUESTS", "2")
    ledger.acquire(entry, "main")
    ledger.acquire(entry, "main")
    with pytest.raises(ledger.QuotaExceeded):
        ledger.acquire(entry, "main")  # tag cap
    ledger.acquire(entry, "light")  # light role is not capped per tag
    with pytest.raises(ledger.QuotaExceeded):
        ledger.acquire(entry, "light")  # daily limit 3 reached
    st = ledger.limiter_state()
    assert st["models"]["gemini:m-test"]["today"] == 3


def test_limiter_rpm_times_out(state_dir):
    entry = {"provider": "gemini", "model": "m-rpm", "rpm": 1, "rpd": 100}
    ledger.acquire(entry, "light")
    with pytest.raises(ledger.LimiterTimeout):
        ledger.acquire(entry, "light", deadline=time.monotonic() + 1)


def test_circuit_breaker_opens_after_three_failures(state_dir):
    assert ledger.circuit_allows("gemini", "m")
    for _ in range(3):
        ledger.record_failure("gemini", "m", "503")
    assert not ledger.circuit_allows("gemini", "m")
    ledger.record_success("gemini", "m")
    assert ledger.circuit_allows("gemini", "m")


def test_est_cost_uses_pricing():
    assert ledger.est_cost("ollama", "anything", 1000, 1000) == 0.0
    assert ledger.est_cost("nope", "x", 10, 10) is None


class Inner(BaseModel):
    a: int


class Outer(BaseModel):
    name: str | None = None
    items: list[Inner]
    tags: dict[str, str] = {}


def test_flatten_inlines_refs_and_drops_anyof():
    s = flatten(Outer)
    text = json.dumps(s)
    assert "$ref" not in text and "anyOf" not in text and "additionalProperties" not in text
    assert s["required"] == ["items"]
    assert s["properties"]["items"]["items"]["properties"]["a"]["type"] == "integer"
    assert s["properties"]["name"]["type"] == "string"


def test_strip_json():
    assert strip_json('<think>x</think>```json\n{"a": 1}\n```') == '{"a": 1}'


def test_offline_cache_miss_without_fake(state_dir, monkeypatch):
    llm.set_fake(None)
    monkeypatch.setattr(llm, "provider_chain", lambda role, est=0, profile=None: [
        {"provider": "gemini", "model": "m", "base_url": "x", "key_env": "K", "_primary": True}])
    with pytest.raises(cache.OfflineCacheMiss):
        llm.complete("main", [{"role": "user", "content": "hi"}])


def test_failover_to_next_provider_and_cache(state_dir, monkeypatch):
    """First provider fails (auth), second answers; the answer is cached and replayed offline."""
    llm.set_fake(None)
    monkeypatch.setenv("KAYA_OFFLINE", "0")
    chain = [{"provider": "gemini", "model": "a", "base_url": "x", "key_env": "K", "rpm": 100, "_primary": True},
             {"provider": "nvidia", "model": "b", "base_url": "y", "key_env": "K", "rpm": 100, "_primary": False}]
    monkeypatch.setattr(llm, "provider_chain", lambda role, est=0, profile=None: [dict(e) for e in chain])
    calls = []

    def fake_request(e, messages, tools, result_model, effort, max_tokens, deadline):
        calls.append(e["provider"])
        if e["provider"] == "gemini":
            raise llm._Failover("AuthenticationError: bad key")
        return llm.LLMResponse(message={"role": "assistant", "content": "hello"}, parsed=None, finish_reason="stop",
                               usage=llm.CallUsage("cloud", e["provider"], e["model"], "none", 10, 2))

    monkeypatch.setattr(llm, "_openai_request", fake_request)
    msgs = [{"role": "user", "content": "hi"}]
    r = llm.complete("main", msgs, specialist="t")
    assert r.content == "hello" and r.usage.provider == "nvidia" and calls == ["gemini", "nvidia"]
    recs = ledger.read_ledger()
    assert [x["status"] for x in recs if x.get("kind") == "llm"] == ["error: failover", "ok"]
    monkeypatch.setenv("KAYA_OFFLINE", "1")
    r2 = llm.complete("main", msgs, specialist="t")
    assert r2.usage.cache_hit and r2.content == "hello" and calls == ["gemini", "nvidia"]


def test_server_errors_retry_then_failover(state_dir, monkeypatch):
    llm.set_fake(None)
    monkeypatch.setenv("KAYA_OFFLINE", "0")
    monkeypatch.setattr(llm, "_sleep", lambda s, d: None)
    chain = [{"provider": "gemini", "model": "a", "base_url": "x", "key_env": "K", "rpm": 100, "_primary": True}]
    monkeypatch.setattr(llm, "provider_chain", lambda role, est=0, profile=None: [dict(e) for e in chain])
    n = {"c": 0}

    def always_503(*a, **k):
        n["c"] += 1
        raise llm._Retryable("503 overloaded", "server")

    monkeypatch.setattr(llm, "_openai_request", always_503)
    with pytest.raises(llm.NoProviderAvailable):
        llm.complete("main", [{"role": "user", "content": "x"}])
    assert n["c"] == 3  # first try + 2 retries, then fail over (nothing left)


def test_run_timeout(state_dir, monkeypatch):
    llm.set_fake(None)
    monkeypatch.setenv("KAYA_OFFLINE", "0")
    chain = [{"provider": "gemini", "model": "a", "base_url": "x", "key_env": "K", "rpm": 100, "_primary": True}]
    monkeypatch.setattr(llm, "provider_chain", lambda role, est=0, profile=None: [dict(e) for e in chain])
    with pytest.raises(llm.RunTimeout):
        llm.complete("main", [{"role": "user", "content": "x"}], deadline=time.monotonic() - 1)


def test_private_profile_never_uses_cloud(monkeypatch):
    monkeypatch.setenv("KAYA_PROFILE", "private")
    chain = llm.provider_chain("main")
    assert [e["provider"] for e in chain] == ["ollama"]
    assert chain[0]["base_url"].startswith("http://localhost") or "127.0.0.1" in chain[0]["base_url"]


def test_ollama_message_conversion():
    msgs = [{"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "f", "arguments": "{\"x\": 1}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "{}"}]
    out = llm._to_ollama_messages(msgs)
    assert out[0]["tool_calls"][0]["function"]["arguments"] == {"x": 1}
    assert out[1]["tool_name"] == "f"


def test_tag_cap_counts_backups_and_never_fails_over(state_dir, monkeypatch):
    """Main-role attempts count against the tag on every provider; a tag-cap hit propagates (no failover)."""
    llm.set_fake(None)
    monkeypatch.setenv("KAYA_OFFLINE", "0")
    monkeypatch.setenv("KAYA_TAG_MAX_REQUESTS", "1")
    chain = [{"provider": "gemini", "model": "a", "base_url": "x", "key_env": "K", "rpm": 100, "_primary": True},
             {"provider": "nvidia", "model": "b", "base_url": "y", "key_env": "K", "rpm": 100, "_primary": False}]
    monkeypatch.setattr(llm, "provider_chain", lambda role, est=0, profile=None: [dict(e) for e in chain])
    tried = []

    def req(e, *a, **k):
        tried.append(e["provider"])
        raise llm._Failover("AuthenticationError")

    monkeypatch.setattr(llm, "_openai_request", req)
    with pytest.raises(ledger.TagCapExceeded):
        llm.complete("main", [{"role": "user", "content": "x"}])
    assert tried == ["gemini"]  # the backup attempt was refused by the cap, not sent
    with pytest.raises(ledger.TagCapExceeded):
        llm.complete("main", [{"role": "user", "content": "y"}])
    assert tried == ["gemini"]


def test_rate_limit_waits_twice_then_fails_over(state_dir, monkeypatch):
    llm.set_fake(None)
    monkeypatch.setenv("KAYA_OFFLINE", "0")
    monkeypatch.setattr(llm, "_sleep", lambda s, d: None)
    monkeypatch.setattr(ledger, "penalize", lambda e, minutes=10: None)
    chain = [{"provider": "gemini", "model": "a", "base_url": "x", "key_env": "K", "rpm": 100, "_primary": True}]
    monkeypatch.setattr(llm, "provider_chain", lambda role, est=0, profile=None: [dict(e) for e in chain])
    n = {"c": 0}

    def r429(*a, **k):
        n["c"] += 1
        raise llm._Retryable("429 retryDelay: 1s", "rate", 1.0)

    monkeypatch.setattr(llm, "_openai_request", r429)
    with pytest.raises(llm.NoProviderAvailable):
        llm.complete("light", [{"role": "user", "content": "x"}])
    assert n["c"] == 3


def test_circuit_half_open_single_probe(state_dir, monkeypatch):
    for _ in range(3):
        ledger.record_failure("gemini", "p", "503")
    st = json.loads((state_dir / "runs" / "health.json").read_text())
    st["gemini:p"]["open_until"] = time.time() - 1
    (state_dir / "runs" / "health.json").write_text(json.dumps(st))
    assert ledger.circuit_allows("gemini", "p") is True   # the probe
    assert ledger.circuit_allows("gemini", "p") is False  # others wait while it runs
