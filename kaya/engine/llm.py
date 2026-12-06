"""Provider-agnostic LLM access: the one entry point `complete()` (plan.md section 8 item 1).

One call = one model request (a tool-phase request, or a final structured-output request). The tool loop in
`loop.py` calls `complete()` repeatedly. This module handles:
- provider selection from config/capabilities.json (cloud failover chain, light role, private Ollama model);
- the LLM cache (no successful call is ever repeated) and KAYA_OFFLINE replay;
- the cross-process rate limiter, per-WP request caps and the circuit breaker (ledger.py);
- retries (500/503/timeouts: 5 s then 15 s; 429: the server's delay once) and failover along the chain;
- structured output in the mode api_check recorded (parse, json_object, prompt) with Pydantic validation and one
  repair retry; `finish_reason == "length"` retried once with double max tokens;
- the Ollama native adapter for the private profile, which never fails over to a cloud provider.
Tests inject a FakeLLM with `set_fake()`; it is consulted before anything else.
"""
from __future__ import annotations

import json
import random
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from kaya.engine import cache, config, ledger
from kaya.engine.jsonschema import flatten, strip_json


class LLMError(RuntimeError):
    """Base class for LLM failures the engine reports as a failed or needs_review envelope."""


class NoProviderAvailable(LLMError):
    """Every provider in the chain failed, is cooling down or is out of quota."""


class RunTimeout(LLMError):
    """The run's deadline passed before the model answered."""


class _Failover(Exception):
    """Internal: give up on this provider and try the next one."""

    def __init__(self, reason: str, count_failure: bool = True):
        super().__init__(reason)
        self.count_failure = count_failure


@dataclass
class CallUsage:
    """Usage of one model request."""

    profile: str
    provider: str
    model: str
    effort: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_s: float = 0.0
    cost_usd: float | None = 0.0
    cache_hit: bool = False
    prompt_eval_s: float = 0.0  # Ollama counters (private profile): prompt processing and generation time
    eval_s: float = 0.0


@dataclass
class LLMResponse:
    """The assistant message (OpenAI format, as returned), the parsed Result (if requested) and usage."""

    message: dict
    parsed: BaseModel | None
    finish_reason: str | None
    usage: CallUsage
    warnings: list[str] = field(default_factory=list)

    @property
    def content(self) -> str:
        """Text content of the assistant message."""
        return self.message.get("content") or ""

    @property
    def tool_calls(self) -> list[dict]:
        """Tool calls in OpenAI format: [{id, type, function: {name, arguments (JSON string)}}]."""
        return self.message.get("tool_calls") or []


# ------------------------------------------------------------------ fake backend (tests)

FakeFn = Callable[..., dict]
_FAKE: FakeFn | None = None


def set_fake(fn: FakeFn | None) -> None:
    """Install a fake backend: fn(role=, messages=, tools=, result_model=, specialist=) -> {content, tool_calls, parsed}."""
    global _FAKE
    _FAKE = fn


def _from_fake(role: str, messages: list, tools: list | None, result_model: type[BaseModel] | None,
               specialist: str | None, effort: str | None) -> LLMResponse:
    out = _FAKE(role=role, messages=messages, tools=tools, result_model=result_model, specialist=specialist)  # type: ignore[misc]
    msg: dict = {"role": "assistant", "content": out.get("content") or ""}
    calls = out.get("tool_calls") or []
    if calls:
        msg["tool_calls"] = [
            {"id": c.get("id") or f"call_{i}", "type": "function",
             "function": {"name": c["name"], "arguments": json.dumps(c.get("arguments", {}))}}
            for i, c in enumerate(calls)
        ]
    parsed = None
    if result_model is not None and out.get("parsed") is not None:
        parsed = result_model.model_validate(out["parsed"])
        msg["content"] = json.dumps(out["parsed"])
    usage = CallUsage(profile=config.profile(), provider="fake", model="fake-llm", effort=effort or "none",
                      input_tokens=_estimate_tokens(messages), output_tokens=len(msg["content"]) // 4, cost_usd=0.0)
    return LLMResponse(message=msg, parsed=parsed, finish_reason="stop", usage=usage)


# ------------------------------------------------------------------ provider selection

def _estimate_tokens(messages: list) -> int:
    return len(json.dumps(messages, default=str)) // 4


DEFAULT_PRIVATE_ALIAS = "kaya-private"  # alias created by scripts/deploy_private.sh from config/Modelfile.private


def private_entry() -> dict:
    """The local Ollama model entry (capabilities.json profiles.private, else environment defaults)."""
    caps = config.capabilities().get("profiles", {}).get("private", {})
    entry = dict(caps.get("roles", {}).get("main", {}))
    entry.setdefault("provider", "ollama")
    entry["base_url"] = (config.env("OLLAMA_BASE_URL") or entry.get("base_url") or "http://localhost:11434").rstrip("/")
    # the model id comes from capabilities.json (written by api_check --profile private); the environment only overrides it
    entry["model"] = (config.env("KAYA_MODEL_PRIVATE_OVERRIDE") or entry.get("model") or config.env("KAYA_MODEL_PRIVATE")
                      or DEFAULT_PRIVATE_ALIAS)
    entry["num_ctx"] = config.env_int("KAYA_PRIVATE_NUM_CTX") or entry.get("num_ctx") or 16384
    entry.setdefault("features", {})
    return entry


_OLLAMA_UP: dict[str, tuple[float, bool]] = {}


def _ollama_running(base_url: str) -> bool:
    import httpx

    hit = _OLLAMA_UP.get(base_url)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    try:
        ok = httpx.get(f"{base_url}/api/tags", timeout=1.0).status_code == 200
    except Exception:
        ok = False
    _OLLAMA_UP[base_url] = (time.time(), ok)
    return ok


def provider_chain(role: str, est_tokens: int = 0, profile: str | None = None) -> list[dict]:
    """Ordered provider entries to try for a role. Private: only the local model, never a cloud provider."""
    profile = profile or config.profile()
    if profile == "private":
        return [private_entry()]
    cloud = config.capabilities().get("profiles", {}).get("cloud", {})
    chain = [dict(e) for e in cloud.get("chain", [])]
    entries: list[dict] = []
    if role == "light" and cloud.get("light"):
        entries.append(dict(cloud["light"]))
    entries += chain
    if config.capabilities().get("profiles", {}).get("private"):
        pe = private_entry()
        if est_tokens <= config.env_int("KAYA_PRIVATE_MAX_INPUT_TOKENS", 8000) and _ollama_running(pe["base_url"]):
            entries.append(pe)
    for i, e in enumerate(entries):
        e["_primary"] = i == 0
    return entries


# ------------------------------------------------------------------ public entry point

def complete(role: str, messages: list[dict], tools: list[dict] | None = None,
             result_model: type[BaseModel] | None = None, effort: str | None = None,
             max_tokens: int | None = None, specialist: str | None = None,
             deadline: float | None = None) -> LLMResponse:
    """Send one request to the model for `role` ('main' or 'light') and return its answer.

    tools: OpenAI-format tool schemas (tool phase; no result_model). result_model: a Pydantic class for the final
    structured answer (no tools). effort: reasoning_effort to send (dropped where unsupported). deadline:
    time.monotonic() value after which the call raises RunTimeout instead of waiting.
    """
    if tools and result_model is not None:
        raise ValueError("complete(): use tools (tool phase) or result_model (final phase), not both")
    max_tokens = max_tokens or 8000
    if _FAKE is not None:
        return _from_fake(role, messages, tools, result_model, specialist, effort)
    est = _estimate_tokens(messages) + (_estimate_tokens(tools) if tools else 0)
    entries = provider_chain(role, est)
    if not entries:
        raise NoProviderAvailable("no provider configured: run scripts/api_check.py (config/capabilities.json)")
    schema = result_model.model_json_schema() if result_model is not None else None
    keys = [_cache_key(e, effort, messages, tools, schema) for e in entries]
    for e, k in zip(entries, keys):
        hit = cache.get(k)
        if hit is not None:
            return _from_cache(hit, e, result_model)
    if config.offline():
        raise cache.OfflineCacheMiss("KAYA_OFFLINE=1 and this request is not in the LLM cache")
    reasons: list[str] = []
    for e, k in zip(entries, keys):
        name = ledger.model_key(e["provider"], e["model"])
        if e.get("max_prompt_tokens") and est > int(e["max_prompt_tokens"]):
            reasons.append(f"{name}: prompt too long for this provider")
            continue
        if not ledger.circuit_allows(e["provider"], e["model"]):
            reasons.append(f"{name}: circuit open")
            continue
        try:
            resp, record = _call_entry(e, role, messages, tools, result_model, effort, max_tokens, specialist, deadline)
        except _Failover as f:
            reasons.append(f"{name}: {f}")
            if f.count_failure:
                ledger.record_failure(e["provider"], e["model"], str(f))
            _log(f"failover from {name}: {f}")
            continue
        ledger.record_success(e["provider"], e["model"])
        if resp.parsed is not None or (result_model is None and resp.finish_reason != "length"):
            cache.put(k, record)
        return resp
    raise NoProviderAvailable("; ".join(reasons) or "no provider available")


def _cache_key(e: dict, effort: str | None, messages: list, tools: list | None, schema: dict | None) -> str:
    return cache.make_key(provider=e["provider"], model=e["model"], effort=effort or "none",
                          messages=messages, tools=tools or [], schema=schema or {})


def _from_cache(hit: dict, e: dict, result_model: type[BaseModel] | None) -> LLMResponse:
    parsed = None
    if result_model is not None and hit.get("parsed") is not None:
        try:
            parsed = result_model.model_validate(hit["parsed"])
        except ValidationError:
            parsed = None
    u = hit.get("usage", {})
    usage = CallUsage(profile=u.get("profile", config.profile()), provider=hit.get("provider", e["provider"]),
                      model=hit.get("model", e["model"]), effort=u.get("effort", "none"),
                      input_tokens=u.get("input_tokens", 0), output_tokens=u.get("output_tokens", 0),
                      latency_s=u.get("latency_s", 0.0), cost_usd=u.get("cost_usd", 0.0), cache_hit=True)
    return LLMResponse(message=hit["message"], parsed=parsed, finish_reason=hit.get("finish_reason"), usage=usage)


def _log(msg: str) -> None:
    print(f"[kaya.llm] {msg}", file=sys.stderr, flush=True)


# ------------------------------------------------------------------ one provider

def _remaining(deadline: float | None) -> float:
    return float("inf") if deadline is None else deadline - time.monotonic()


def _sleep(seconds: float, deadline: float | None) -> None:
    if _remaining(deadline) <= seconds + 1:
        raise RunTimeout("run deadline reached while waiting to retry")
    time.sleep(seconds)


def _call_entry(e: dict, role: str, messages: list, tools: list | None, result_model: type[BaseModel] | None,
                effort: str | None, max_tokens: int, specialist: str | None,
                deadline: float | None) -> tuple[LLMResponse, dict]:
    """Call one provider with retries. Returns (response, cache record) or raises _Failover / RunTimeout."""
    s = config.settings().get("llm", {})
    backoff = list(s.get("retry_backoff_s", [5, 15]))
    rate_waits = 0
    length_retried = False
    attempt = 0
    while True:
        if _remaining(deadline) < 2:
            raise RunTimeout("run deadline reached before the model answered")
        try:
            ledger.acquire(e, role, deadline)
        except ledger.TagCapExceeded:
            raise  # the work package's share is used up: never fail over around it
        except ledger.QuotaExceeded as q:
            raise _Failover(str(q), count_failure=False)
        except ledger.LimiterTimeout as lt:
            if _remaining(deadline) < 5:
                raise RunTimeout(str(lt))
            raise _Failover(str(lt), count_failure=False)
        t0 = time.monotonic()
        feats = e.get("features", {})
        effort_sent = effort if (effort and feats.get("reasoning_effort", True)
                                 and e["provider"] != "ollama") else None
        # per-provider adjustments from capabilities.json (e.g. a reasoning model that over-thinks at "high")
        if effort_sent:
            effort_sent = (feats.get("effort_map") or {}).get(effort_sent, effort_sent)
        tokens_sent = int(max_tokens * float(feats.get("max_tokens_multiplier", 1)))
        try:
            if e["provider"] == "ollama":
                resp = _ollama_request(e, messages, tools, result_model, max_tokens, deadline)
            else:
                resp = _openai_request(e, messages, tools, result_model, effort_sent, tokens_sent, deadline)
        except _Retryable as r:
            _ledger_entry(e, role, specialist, 0, 0, time.monotonic() - t0, f"error: {r}")
            if r.kind == "rate":
                if r.daily:
                    ledger.learn_daily_limit(e, str(r))
                    ledger.open_circuit(e["provider"], e["model"], 1800, str(r))
                    raise _Failover(f"daily quota exhausted: {r}", count_failure=False)
                if rate_waits >= 2:  # plan 8.3: wait the server delay and retry twice, then fail over
                    raise _Failover(f"rate limited: {r}")
                rate_waits += 1
                ledger.penalize(e)
                wait = min(r.retry_after or 20.0, float(s.get("max_rate_limit_wait_s", 90)))
                if _remaining(deadline) < wait + 5:
                    raise _Failover(f"rate limited and no time to wait: {r}")
                _sleep(wait, deadline)
                continue
            if attempt >= len(backoff):
                raise _Failover(f"server error after {attempt + 1} attempts: {r}")
            delay = backoff[attempt] * (1 + random.uniform(-0.2, 0.2))
            attempt += 1
            if _remaining(deadline) < delay + 5:
                raise _Failover(f"server error and no time to retry: {r}")
            _sleep(delay, deadline)
            continue
        except _Failover:
            _ledger_entry(e, role, specialist, 0, 0, time.monotonic() - t0, "error: failover")
            raise
        latency = time.monotonic() - t0
        if resp.finish_reason == "length" and not length_retried and (result_model is not None or not resp.tool_calls):
            length_retried = True
            _ledger_entry(e, role, specialist, resp.usage.input_tokens, resp.usage.output_tokens, latency, "length")
            max_tokens *= 2
            continue
        cost = ledger.est_cost(e["provider"], e["model"], resp.usage.input_tokens, resp.usage.output_tokens)
        resp.usage.latency_s = round(latency, 2)
        resp.usage.cost_usd = cost
        resp.usage.effort = effort_sent or "none"
        resp.usage.profile = "private" if e["provider"] == "ollama" else "cloud"
        _ledger_entry(e, role, specialist, resp.usage.input_tokens, resp.usage.output_tokens, latency, "ok", cost)
        record = {"provider": e["provider"], "model": e["model"], "message": resp.message,
                  "parsed": resp.parsed.model_dump(mode="json") if resp.parsed is not None else None,
                  "finish_reason": resp.finish_reason, "usage": asdict(resp.usage), "created_at": ledger.now_iso()}
        return resp, record


def _ledger_entry(e: dict, role: str, specialist: str | None, tin: int, tout: int, latency: float, status: str,
                  cost: float | None = None) -> None:
    ledger.append({"kind": "llm", "specialist": specialist, "role": role, "profile": config.profile(),
                   "provider": e["provider"], "model": e["model"], "input_tokens": tin, "output_tokens": tout,
                   "latency_s": round(latency, 2), "est_cost_usd": cost, "status": status})


class _Retryable(Exception):
    """Internal: a transient error (kind 'server' or 'rate')."""

    def __init__(self, msg: str, kind: str, retry_after: float | None = None, daily: bool = False):
        super().__init__(msg[:400])
        self.kind = kind
        self.retry_after = retry_after
        self.daily = daily


# ------------------------------------------------------------------ OpenAI-compatible providers

_CLIENTS: dict[tuple, Any] = {}
_MODE_OVERRIDE: dict[str, str] = {}
_FEATURE_OFF: dict[str, set] = {}


def _client(e: dict):
    from openai import OpenAI

    key = config.env(e.get("key_env") or "")
    if not key:
        raise _Failover(f"{e.get('key_env')} is not set", count_failure=False)
    ck = (e["base_url"], e.get("key_env"))
    if ck not in _CLIENTS:
        _CLIENTS[ck] = OpenAI(api_key=key, base_url=e["base_url"], max_retries=0, timeout=300)
    return _CLIENTS[ck]


def assistant_message(m: Any) -> dict:
    """Keep role, content, tool_calls and extra_content (Gemini thought signatures) exactly as returned."""
    d = m.model_dump(exclude_none=True, exclude={"parsed"}, warnings=False)
    out = {k: v for k, v in d.items() if k in ("role", "content", "tool_calls", "extra_content")}
    out.setdefault("content", "")
    out["role"] = "assistant"
    if "tool_calls" in out:
        out["tool_calls"] = [{k: v for k, v in c.items() if k in ("id", "type", "function", "extra_content")}
                             for c in out["tool_calls"]]
    return out


def _schema_note(result_model: type[BaseModel]) -> dict:
    return {"role": "system", "content": "Reply with one JSON object only, no prose, matching this JSON schema: "
            + json.dumps(flatten(result_model))}


def _retry_after(msg: str) -> float | None:
    m = re.search(r"retry(?:Delay)?[\"'\s:]*(?:in\s*)?(\d+(?:\.\d+)?)\s*s", msg, flags=re.I)
    return float(m.group(1)) if m else None


def _openai_request(e: dict, messages: list, tools: list | None, result_model: type[BaseModel] | None,
                    effort: str | None, max_tokens: int, deadline: float | None) -> LLMResponse:
    import openai

    client = _client(e)
    timeout = min(float(config.settings().get("llm", {}).get("call_timeout_s", 180)), max(5.0, _remaining(deadline) - 1))
    name = ledger.model_key(e["provider"], e["model"])
    off = _FEATURE_OFF.setdefault(name, set())
    feats = e.get("features", {})

    def kwargs(**extra):
        kw: dict = {"model": e["model"], "timeout": timeout, **extra}
        if effort and "reasoning_effort" not in off:
            kw["reasoning_effort"] = effort
        param = "max_completion_tokens" if (feats.get("max_tokens_param") == "max_completion_tokens"
                                            or "max_tokens" in off) else "max_tokens"
        kw[param] = max_tokens
        return kw

    after_tools = any(m.get("role") == "tool" for m in messages)
    mode = None
    if result_model is not None:
        mode = _MODE_OVERRIDE.get(name) or feats.get("structured_output_after_tools" if after_tools else "structured_output") or "json_object"
    for _ in range(4):
        try:
            if result_model is None:
                extra = {"tools": tools, "tool_choice": "auto"} if tools else {}
                r = client.chat.completions.create(messages=messages, **kwargs(**extra))
                return _wrap(e, r, None)
            if mode == "parse":
                try:
                    r = client.chat.completions.parse(messages=messages, response_format=result_model, **kwargs())
                except (ValidationError, json.JSONDecodeError) as ve:
                    return _repair(e, client, messages, result_model, kwargs, str(ve), "")
                resp = _wrap(e, r, None)
                parsed = r.choices[0].message.parsed
                resp.parsed = parsed if isinstance(parsed, result_model) else None
                return resp
            msgs = [_schema_note(result_model)] + messages
            extra = {"response_format": {"type": "json_object"}} if mode == "json_object" else {}
            r = client.chat.completions.create(messages=msgs, **kwargs(**extra))
            resp = _wrap(e, r, None)
            if resp.finish_reason == "length":
                return resp
            try:
                resp.parsed = result_model.model_validate_json(strip_json(resp.content))
                return resp
            except ValidationError as ve:
                return _repair(e, client, msgs + [resp.message], result_model, kwargs, str(ve), mode)
        except openai.LengthFinishReasonError:
            return LLMResponse(message={"role": "assistant", "content": ""}, parsed=None, finish_reason="length",
                               usage=CallUsage("cloud", e["provider"], e["model"], effort or "none"))
        except openai.ContentFilterFinishReasonError:
            return LLMResponse(message={"role": "assistant", "content": ""}, parsed=None,
                               finish_reason="content_filter", usage=CallUsage("cloud", e["provider"], e["model"], effort or "none"))
        except openai.RateLimitError as err:
            msg = str(err)
            if "limit: 0" in msg:
                raise _Failover(f"no free quota (limit: 0): {msg[:200]}", count_failure=False)
            daily = bool(re.search(r"per ?day|PerDay|daily", msg, flags=re.I))
            raise _Retryable(msg, "rate", _retry_after(msg), daily=daily)
        except openai.APITimeoutError as err:
            # a timed-out call already used up to call_timeout_s: fail over instead of repeating it
            raise _Failover(f"{type(err).__name__}: {err}")
        except openai.InternalServerError as err:
            raise _Retryable(f"{type(err).__name__}: {err}", "server")
        except openai.APIConnectionError as err:
            _reraise_guard(err)
            raise _Retryable(f"{type(err).__name__}: {err}", "server")
        except (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError) as err:
            raise _Failover(f"{type(err).__name__}: {str(err)[:200]}")
        except (openai.BadRequestError, openai.UnprocessableEntityError) as err:
            msg = str(err).lower()
            if "reasoning" in msg and "reasoning_effort" not in off and effort:
                off.add("reasoning_effort")
                continue
            if "max_tokens" in msg and "max_tokens" not in off:
                off.add("max_tokens")
                continue
            if mode == "parse":
                _MODE_OVERRIDE[name] = mode = "json_object"
                continue
            if mode == "json_object" and ("response_format" in msg or "json" in msg):
                _MODE_OVERRIDE[name] = mode = "prompt"
                continue
            raise _Failover(f"bad request: {str(err)[:300]}", count_failure=False)
        except (TypeError, ValueError) as err:  # the SDK could not convert the schema for parse mode
            if mode == "parse":
                _MODE_OVERRIDE[name] = mode = "json_object"
                continue
            raise
    raise _Failover("could not find request parameters this provider accepts", count_failure=False)


def _reraise_guard(err: Exception) -> None:
    from kaya.engine.profile import PrivateModeViolation

    cause = err
    for _ in range(6):
        if isinstance(cause, PrivateModeViolation):
            raise cause
        cause = cause.__cause__ or cause.__context__
        if cause is None:
            return


def _wrap(e: dict, r: Any, parsed: BaseModel | None) -> LLMResponse:
    choice = r.choices[0]
    u = getattr(r, "usage", None)
    usage = CallUsage(profile="cloud", provider=e["provider"], model=e["model"],
                      effort="none", input_tokens=getattr(u, "prompt_tokens", 0) or 0,
                      output_tokens=getattr(u, "completion_tokens", 0) or 0)
    return LLMResponse(message=assistant_message(choice.message), parsed=parsed,
                       finish_reason=choice.finish_reason, usage=usage)


def _repair(e: dict, client: Any, msgs: list, result_model: type[BaseModel], kwargs: Callable, error: str,
            mode: str) -> LLMResponse:
    """One repair retry: show the model its validation error and ask for corrected JSON."""
    note = [] if mode in ("json_object", "prompt") else [_schema_note(result_model)]
    fix = note + msgs + [{"role": "user", "content": "Your previous answer did not validate against the schema: "
                          + error[:1500] + "\nReply again with one corrected JSON object only."}]
    extra = {"response_format": {"type": "json_object"}} if mode != "prompt" else {}
    r = client.chat.completions.create(messages=fix, **kwargs(**extra))
    resp = _wrap(e, r, None)
    try:
        resp.parsed = result_model.model_validate_json(strip_json(resp.content))
    except ValidationError as ve:
        resp.parsed = None
        resp.warnings.append(f"model answer failed validation after one repair: {str(ve)[:300]}")
    return resp


# ------------------------------------------------------------------ Ollama native adapter (private profile)

def _to_ollama_messages(messages: list) -> list[dict]:
    names = {}
    out = []
    for m in messages:
        role = m.get("role")
        if role == "assistant" and m.get("tool_calls"):
            calls = []
            for c in m["tool_calls"]:
                fn = c.get("function", {})
                names[c.get("id")] = fn.get("name")
                args = fn.get("arguments")
                try:
                    args = json.loads(args) if isinstance(args, str) else (args or {})
                except json.JSONDecodeError:
                    args = {}
                calls.append({"function": {"name": fn.get("name"), "arguments": args}})
            out.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": calls})
        elif role == "tool":
            out.append({"role": "tool", "content": m.get("content") or "",
                        "tool_name": names.get(m.get("tool_call_id"), "")})
        else:
            content = m.get("content")
            if isinstance(content, list):
                texts, images = [], []
                for part in content:
                    if part.get("type") == "text":
                        texts.append(part.get("text", ""))
                    elif part.get("type") == "image_url":
                        url = part.get("image_url", {}).get("url", "")
                        images.append(url.split(",", 1)[-1])
                item = {"role": role, "content": "\n".join(texts)}
                if images:
                    item["images"] = images
                out.append(item)
            else:
                out.append({"role": role, "content": content or ""})
    return out


def _ollama_request(e: dict, messages: list, tools: list | None, result_model: type[BaseModel] | None,
                    max_tokens: int, deadline: float | None) -> LLMResponse:
    import httpx

    s = config.settings()
    timeout = min(float(s.get("llm", {}).get("private_call_timeout_s", 900)), max(5.0, _remaining(deadline) - 1))
    msgs = ([_schema_note(result_model)] if result_model is not None else []) + messages
    out_cap = int(s.get("private", {}).get("max_output_tokens", 3000))  # bounds a CPU run's worst-case generation time
    keep_alive = config.env("KAYA_OLLAMA_KEEP_ALIVE") or s.get("private", {}).get("keep_alive", "30m")
    body: dict = {"model": e["model"], "messages": _to_ollama_messages(msgs), "stream": False, "keep_alive": keep_alive,
                  "options": {"num_ctx": int(e.get("num_ctx") or 16384), "num_predict": int(min(max_tokens, out_cap))}}
    think = config.env_flag("KAYA_PRIVATE_THINK", bool(s.get("private", {}).get("think", False)))
    if e.get("features", {}).get("think_param", True):
        body["think"] = think
    if tools:
        body["tools"] = tools
    if result_model is not None:
        body["format"] = flatten(result_model)
    url = f"{e['base_url']}/api/chat"
    try:
        r = httpx.post(url, json=body, timeout=timeout)
        if r.status_code == 400 and "think" in r.text.lower() and "think" in body:
            body.pop("think")
            r = httpx.post(url, json=body, timeout=timeout)
    except httpx.TimeoutException as err:
        raise _Retryable(f"ollama timeout: {err}", "server")
    except httpx.HTTPError as err:
        _reraise_guard(err)
        raise _Failover(f"ollama not reachable: {err}")
    if r.status_code >= 500:
        raise _Retryable(f"ollama {r.status_code}: {r.text[:200]}", "server")
    if r.status_code >= 400:
        raise _Failover(f"ollama {r.status_code}: {r.text[:200]}", count_failure=False)
    d = r.json()
    m = d.get("message", {}) or {}
    content = re.sub(r"<think>.*?</think>", "", m.get("content") or "", flags=re.S).strip()
    msg: dict = {"role": "assistant", "content": content}
    if m.get("tool_calls"):
        msg["tool_calls"] = [{"id": f"call_{i}", "type": "function",
                              "function": {"name": c["function"]["name"],
                                           "arguments": json.dumps(c["function"].get("arguments") or {})}}
                             for i, c in enumerate(m["tool_calls"])]
    usage = CallUsage(profile="private", provider="ollama", model=e["model"], effort="none",
                      input_tokens=d.get("prompt_eval_count", 0) or 0, output_tokens=d.get("eval_count", 0) or 0,
                      prompt_eval_s=(d.get("prompt_eval_duration") or 0) / 1e9, eval_s=(d.get("eval_duration") or 0) / 1e9)
    finish = "length" if d.get("done_reason") == "length" else "stop"
    resp = LLMResponse(message=msg, parsed=None, finish_reason=finish, usage=usage)
    if result_model is not None and finish != "length":
        try:
            resp.parsed = result_model.model_validate_json(strip_json(content))
        except ValidationError as ve:
            fix = messages + [msg, {"role": "user", "content": "Your answer did not validate: " + str(ve)[:1500]
                                    + "\nReply again with one corrected JSON object only."}]
            body["messages"] = _to_ollama_messages([_schema_note(result_model)] + fix)
            r2 = httpx.post(url, json=body, timeout=timeout)
            d2 = r2.json() if r2.status_code == 200 else {}
            c2 = re.sub(r"<think>.*?</think>", "", (d2.get("message") or {}).get("content") or "", flags=re.S)
            usage.input_tokens += d2.get("prompt_eval_count", 0) or 0
            usage.output_tokens += d2.get("eval_count", 0) or 0
            usage.prompt_eval_s += (d2.get("prompt_eval_duration") or 0) / 1e9
            usage.eval_s += (d2.get("eval_duration") or 0) / 1e9
            try:
                resp.parsed = result_model.model_validate_json(strip_json(c2))
                resp.message = {"role": "assistant", "content": c2}
            except ValidationError as ve2:
                resp.warnings.append(f"model answer failed validation after one repair: {str(ve2)[:300]}")
    return resp
