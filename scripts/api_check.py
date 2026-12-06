"""Live check of the LLM providers and web search the specialists use. Writes config/capabilities.json.

    .venv/bin/python scripts/api_check.py                    # cloud profile (provider from KAYA_CLOUD_PROVIDER, default gemini)
    .venv/bin/python scripts/api_check.py --profile private  # local Ollama model (run by WP-P / deploy_private.sh)

kaya/engine reads config/capabilities.json at runtime: the cloud failover chain (primary provider, then free backups),
the light model, and the private model, each with base URL, key variable, model id, rate limits and the request
features that work (structured-output mode, whether
reasoning_effort is accepted, which max-tokens parameter to send). Judges can point the suite at their own key by
setting KAYA_CLOUD_PROVIDER (and KAYA_MODEL_MAIN where needed) in .env and re-running this script.
Exit code 1 if a REQUIRED check fails for the requested profile. Cloud check: about 10-20 requests. Never prints keys.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:
    pass

import httpx
from pydantic import BaseModel

CAPS_PATH = ROOT / "config" / "capabilities.json"
GEMINI_NATIVE = "https://generativelanguage.googleapis.com/v1beta"
OLLAMA = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
PRIVATE_NUM_CTX = int(os.environ.get("KAYA_PRIVATE_NUM_CTX", "16384"))

# Known OpenAI-compatible providers. "custom" covers anything else (vLLM, Together, a company gateway...).
# rpm/rpd: default request limits per model for the engine's limiter (rpd None = unknown; override with
# KAYA_RPM_<PROVIDER> / KAYA_RPD_<PROVIDER>). max_prompt_tokens: the engine sends only shorter prompts there.
PRESETS = {
    "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai/", "key_env": "GEMINI_API_KEY", "rpm": 8, "rpd": None},
    "nvidia": {"base_url": "https://integrate.api.nvidia.com/v1", "key_env": "NVIDIA_API_KEY", "rpm": 30, "rpd": None},
    "openrouter": {"base_url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY", "rpm": 15, "rpd": 50},
    "groq": {"base_url": "https://api.groq.com/openai/v1", "key_env": "GROQ_API_KEY", "rpm": 25, "rpd": 1000, "max_prompt_tokens": 6000},
    "openai": {"base_url": "https://api.openai.com/v1", "key_env": "OPENAI_API_KEY", "rpm": 50, "rpd": None},
    "anthropic": {"base_url": "https://api.anthropic.com/v1/", "key_env": "ANTHROPIC_API_KEY", "rpm": 50, "rpd": None},
    "custom": {"base_url": os.environ.get("KAYA_BASE_URL", ""), "key_env": "KAYA_API_KEY", "rpm": 30, "rpd": None},
}
# Free providers tried after the primary one, in this order, whenever their key is set. The engine fails over along
# this chain (plan.md section 8); the local private model, if running, is the last resort.
BACKUP_ORDER = ["gemini", "nvidia", "openrouter", "groq"]
# Model-id substrings preferred when picking automatically (each candidate is then tested live; first full pass wins).
AUTO_PREFS = {
    # Substrings matched against the live catalogue, best first; the checks then decide. NVIDIA renamed its catalogue
    # by 2026-12-05 (no gpt-oss-120b, no nemotron-super), so the newer names come first and the old ones stay as fallbacks.
    "nvidia": {"main": ["nemotron-3.5-super", "mistral-large", "kimi-k", "glm-5", "nemotron-3-ultra",
                        "gpt-oss-120b", "nemotron-3-super", "nemotron-super", "llama-3.3-70b", "qwen3"], "light": []},
    "openrouter": {"main": ["gpt-oss-120b", "nemotron", "gemma-4", "qwen3", "llama-3.3-70b", "deepseek"], "light": []},
    "groq": {"main": ["gpt-oss-120b"], "light": []},
}
REQUIRED_CHECKS = ("structured_output", "tool_call", "tool_loop_then_structured")
GEMINI_SKIP = ("image", "tts", "audio", "live", "embed", "vision", "computer", "robotics", "native")
PRIVATE_CANDIDATES = ["kaya-private", os.environ.get("KAYA_MODEL_PRIVATE") or "qwen3.5:9b", "qwen3.5:9b", "qwen3:8b", "qwen3:4b"]

failures: list[str] = []


def say(tag: str, msg: str) -> None:
    print(f"  [{tag}] {msg}", flush=True)


class Capital(BaseModel):
    city: str
    confidence: float


class PartAnswer(BaseModel):
    part_number: str
    in_stock: bool
    confidence: float


class Code(BaseModel):
    code: str


# Deliberately simple schema (type/properties/required/description only): some providers reject additionalProperties.
LOOKUP_TOOL = {
    "type": "function",
    "function": {
        "name": "lookup_part",
        "description": "Look up a part number in the local catalogue. Always call this before answering about a part.",
        "parameters": {
            "type": "object",
            "properties": {"part_number": {"type": "string", "description": "The part number"}},
            "required": ["part_number"],
        },
    },
}
TOOL_RESULT = {"part_number": "ABC-123", "in_stock": True, "qty": 4}


def strip_json(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.S)
    if m:
        text = m.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if start != -1 and end > start else text


# ---------------------------------------------------------------- OpenAI-compatible providers (cloud profile)

def _call(fn, feats: dict, **kw):
    """Call fn, dropping a parameter the provider rejects and remembering that in feats."""
    import openai

    for _ in range(4):
        args = dict(kw)
        if not feats.get("reasoning_effort", True):
            args.pop("reasoning_effort", None)
        if feats.get("max_tokens_param") == "max_completion_tokens" and "max_tokens" in args:
            args["max_completion_tokens"] = args.pop("max_tokens")
        try:
            return fn(**args)
        except openai.BadRequestError as e:
            msg = str(e).lower()
            if "reasoning" in msg and feats.get("reasoning_effort", True) and "reasoning_effort" in args:
                feats["reasoning_effort"] = False
                continue
            if "max_tokens" in msg and feats.get("max_tokens_param", "max_tokens") == "max_tokens":
                feats["max_tokens_param"] = "max_completion_tokens"
                continue
            raise
    raise RuntimeError("could not find request parameters this provider accepts")


def structured(client, model: str, feats: dict, msgs: list, schema_model, key: str):
    """Try schema-enforced parsing, then JSON mode, then schema-in-prompt. Records the mode that worked under feats[key]."""
    import openai
    from pydantic import ValidationError

    errors = []
    schema_note = {"role": "system", "content": "Reply with one JSON object only, no prose, matching this JSON schema: "
                   + json.dumps(schema_model.model_json_schema())}
    for mode in ("parse", "json_object", "prompt"):
        try:
            if mode == "parse":
                r = _call(client.chat.completions.parse, feats, model=model, messages=msgs, response_format=schema_model,
                          reasoning_effort="low", max_tokens=4000)
                out = r.choices[0].message.parsed
                if out is None:
                    raise ValueError(f"parsed is None (finish_reason={r.choices[0].finish_reason})")
            else:
                extra = {"response_format": {"type": "json_object"}} if mode == "json_object" else {}
                r = _call(client.chat.completions.create, feats, model=model, messages=[schema_note] + msgs,
                          reasoning_effort="low", max_tokens=4000, **extra)
                out = schema_model.model_validate_json(strip_json(r.choices[0].message.content or ""))
            feats[key] = mode
            return out, r
        except (openai.BadRequestError, openai.LengthFinishReasonError, openai.UnprocessableEntityError,
                ValidationError, ValueError) as e:
            errors.append(f"{mode}: {type(e).__name__}: {str(e)[:200]}")
    raise RuntimeError("no structured-output mode worked: " + " | ".join(errors))


def assistant_message(m) -> dict:
    """The engine's rule: keep role, content, tool_calls and any extra_content (Gemini thought signatures); drop the rest."""
    d = m.model_dump(exclude_none=True)
    out = {k: v for k, v in d.items() if k in ("role", "content", "tool_calls", "extra_content")}
    out.setdefault("content", "")
    if "tool_calls" in out:
        out["tool_calls"] = [{k: v for k, v in c.items() if k in ("id", "type", "function", "extra_content")} for c in out["tool_calls"]]
    return out


def check_openai_model(client, model: str, required: bool) -> dict:
    """Run the engine's three request shapes against one model. Returns {features, checks}."""
    feats: dict = {}
    checks: dict = {}

    def run(name, fn, req=required):
        t0 = time.time()
        try:
            detail = fn()
            checks[name] = {"ok": True, "detail": detail, "seconds": round(time.time() - t0, 1)}
            say("ok", f"{model} {name}: {detail}")
        except Exception as e:  # report every failure, never crash the check
            checks[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:600]}
            say("FAIL" if req else "warn", f"{model} {name}: {checks[name]['error']}")
            if req:
                failures.append(f"{model} {name}")

    def so():
        out, r = structured(client, model, feats, [{"role": "user", "content": "Capital of France? Give a confidence between 0 and 1."}], Capital, "structured_output")
        u = getattr(r, "usage", None)
        return f"{out.city} via {feats['structured_output']}; tokens {getattr(u, 'prompt_tokens', '?')} in / {getattr(u, 'completion_tokens', '?')} out"

    def tool_call():
        r = _call(client.chat.completions.create, feats, model=model, tools=[LOOKUP_TOOL], tool_choice="auto",
                  reasoning_effort="low", max_tokens=4000,
                  messages=[{"role": "user", "content": "Use the lookup_part tool for part number ABC-123."}])
        calls = r.choices[0].message.tool_calls or []
        assert calls, f"no tool call (finish_reason={r.choices[0].finish_reason})"
        return f"called {calls[0].function.name}({calls[0].function.arguments})"

    def tool_loop_then_structured():
        msgs = [{"role": "user", "content": "Is part ABC-123 in stock? Use the lookup_part tool, then answer."}]
        used_tool = False
        for _ in range(4):
            r = _call(client.chat.completions.create, feats, model=model, messages=msgs, tools=[LOOKUP_TOOL],
                      tool_choice="auto", reasoning_effort="low", max_tokens=4000)
            m = r.choices[0].message
            msgs.append(assistant_message(m))
            if not m.tool_calls:
                break
            used_tool = True
            for c in m.tool_calls:
                msgs.append({"role": "tool", "tool_call_id": c.id, "content": json.dumps(TOOL_RESULT)})
        else:
            raise RuntimeError("tool loop did not finish in 4 turns")
        assert used_tool, "the model answered without calling the tool"
        msgs.append({"role": "user", "content": "Now give the final answer as JSON with part_number, in_stock and confidence."})
        out, _ = structured(client, model, feats, msgs, PartAnswer, "structured_output_after_tools")
        assert out.in_stock is True, f"final answer ignored the tool result: {out}"
        return f"tool result used; final answer via {feats['structured_output_after_tools']}"

    run("structured_output", so)
    run("tool_call", tool_call)
    run("tool_loop_then_structured", tool_loop_then_structured)
    feats.setdefault("reasoning_effort", True)
    feats.setdefault("max_tokens_param", "max_tokens")
    return {"features": feats, "checks": checks}


def gemini_candidates(key: str, lite: bool) -> list[str]:
    names, token = [], None
    for _ in range(10):
        params = {"pageSize": 1000, **({"pageToken": token} if token else {})}
        r = httpx.get(f"{GEMINI_NATIVE}/models", params=params, headers={"x-goog-api-key": key}, timeout=30)
        r.raise_for_status()
        d = r.json()
        names += [m["name"].removeprefix("models/") for m in d.get("models", [])
                  if "generateContent" in m.get("supportedGenerationMethods", [])]
        token = d.get("nextPageToken")
        if not token:
            break
    ranked = []
    for n in names:
        low = n.lower()
        if "gemini" not in low or "flash" not in low or any(w in low for w in GEMINI_SKIP):
            continue
        if ("lite" in low) != lite:
            continue
        v = re.search(r"gemini-(\d+(?:\.\d+)?)", low)
        # stable releases first (reliability), then newest version, then the plainest name
        ranked.append((any(w in low for w in ("preview", "exp")), -(float(v.group(1)) if v else 0.0), len(n), n))
    return [n for *_, n in sorted(ranked)]


def auto_candidates(provider: str, client, key: str, lite: bool) -> list[str]:
    if provider == "gemini":
        return gemini_candidates(key, lite)
    prefs = AUTO_PREFS.get(provider, {}).get("light" if lite else "main", [])
    ids = sorted(m.id for m in client.models.list())
    if provider == "openrouter":
        ids = [i for i in ids if i.endswith(":free")]  # free models only; paid use is a deliberate choice
    out: list[str] = []
    for p in prefs:
        out += [i for i in ids if p in i.lower() and i not in out]
    return out


def ping(client, name: str) -> tuple[bool, str]:
    """One tiny request. Skips models with no free quota ('limit: 0'), missing models, and providers that are down."""
    import openai

    for attempt in range(2):
        try:
            client.chat.completions.create(model=name, max_tokens=300, messages=[{"role": "user", "content": "Reply with: ok"}])
            return True, ""
        except openai.RateLimitError as e:
            if "limit: 0" in str(e) or attempt == 1:
                return False, f"no usable quota ({str(e)[:160]})"
            time.sleep(20)
        except openai.InternalServerError as e:  # 500/503 "overloaded": retry once, then move on
            if attempt == 1:
                return False, f"server error ({str(e)[:160]})"
            time.sleep(10)
        except (openai.NotFoundError, openai.BadRequestError, openai.PermissionDeniedError, openai.AuthenticationError,
                openai.APIConnectionError, openai.APITimeoutError) as e:
            return False, f"{type(e).__name__}: {str(e)[:160]}"
    return False, "unavailable"


def _int(v: str | None) -> int | None:
    try:
        return int(v) if v not in (None, "") else None
    except ValueError:
        return None


def select(provider: str, client, candidates: list[str], label: str, preset: dict) -> dict | None:
    """First candidate that answers and passes every required check, as a capabilities entry."""
    for name in candidates[:4]:
        ok, why = ping(client, name)
        if not ok:
            say("warn", f"{provider} {name}: {why}")
            continue
        res = check_openai_model(client, name, required=False)
        if all(res["checks"].get(c, {}).get("ok") for c in REQUIRED_CHECKS):
            say("ok", f"{label} model: {provider} {name}")
            up = provider.upper()
            return {"provider": provider, "base_url": preset["base_url"], "key_env": preset["key_env"], "model": name,
                    "rpm": _int(os.environ.get(f"KAYA_RPM_{up}")) or preset["rpm"],
                    "rpd": _int(os.environ.get(f"KAYA_RPD_{up}")) or preset.get("rpd"),
                    "max_prompt_tokens": preset.get("max_prompt_tokens"), **res}
        say("warn", f"{provider} {name}: failed a required check; trying the next model")
    return None


def check_cloud(caps: dict) -> None:
    """Build the failover chain: the primary provider first, then every free backup whose key is set."""
    from openai import OpenAI

    primary = os.environ.get("KAYA_CLOUD_PROVIDER", "gemini").strip().lower()
    if primary not in PRESETS:
        failures.append(f"unknown KAYA_CLOUD_PROVIDER={primary!r}")
        say("FAIL", f"unknown KAYA_CLOUD_PROVIDER={primary!r}; use one of {sorted(PRESETS)}")
        return
    chain: list[dict] = []
    light = None
    for provider in [primary] + [p for p in BACKUP_ORDER if p != primary]:
        preset = PRESETS[provider]
        key = os.environ.get(preset["key_env"], "").strip()
        role = "primary" if provider == primary else "backup"
        if not key or not preset["base_url"]:
            if provider == primary:
                say("warn", f"primary provider {provider}: {preset['key_env']} is not set")
            continue
        print(f"== Cloud provider {provider} ({role}) at {preset['base_url']}")
        client = OpenAI(api_key=key, base_url=preset["base_url"], max_retries=1, timeout=180)
        env_main = os.environ.get("KAYA_MODEL_MAIN", "").strip() if provider == primary else ""
        try:
            cands = [env_main] if env_main else auto_candidates(provider, client, key, lite=False)
        except Exception as e:
            say("warn", f"{provider}: could not list models ({type(e).__name__}: {str(e)[:160]})")
            continue
        if not cands:
            say("warn", f"{provider}: no candidate model" + ("; set KAYA_MODEL_MAIN" if provider == primary else ""))
            continue
        entry = select(provider, client, cands, "main", preset)
        if not entry:
            continue
        chain.append(entry)
        if provider == primary and light is None:
            env_light = os.environ.get("KAYA_MODEL_LIGHT", "").strip()
            try:
                lc = [env_light] if env_light else auto_candidates(provider, client, key, lite=True)
            except Exception:
                lc = []
            light = select(provider, client, lc, "light", preset) if lc else None
    full = [e for e in chain if not e.get("max_prompt_tokens")]
    if not full:
        failures.append("no cloud provider works for documents")
        say("FAIL", "no cloud provider passed the checks with full-size prompts. Check the keys in .env "
                    "(GEMINI_API_KEY, NVIDIA_API_KEY, OPENROUTER_API_KEY) and re-run")
        return
    if chain[0]["provider"] != primary:
        say("warn", f"primary provider {primary} is not working right now; the suite starts on "
                    f"{chain[0]['provider']} {chain[0]['model']} and fails back automatically when it recovers")
    if len(full) < 2:
        say("warn", "only one document-capable provider: if it goes down, LLM runs wait or fall back to the slow local "
                    "model. Add another free key: NVIDIA_API_KEY (https://build.nvidia.com) or OPENROUTER_API_KEY")
    say("ok", "failover chain: " + " -> ".join(f"{e['provider']}:{e['model']}" for e in chain))
    caps.setdefault("profiles", {})["cloud"] = {"primary": primary, "chain": chain, "light": light, "web": check_web()}


def check_web() -> dict:
    web: dict = {}
    key = os.environ.get("TAVILY_API_KEY", "").strip()
    if key:
        try:
            from tavily import TavilyClient

            res = TavilyClient(api_key=key).search(query="Cummins C1000 D6E diesel generator spec sheet", max_results=3)
            n = len(res.get("results", []))
            assert n > 0, "no results"
            web["tavily"] = {"ok": True, "results": n}
            say("ok", f"Tavily search: {n} results")
        except Exception as e:
            web["tavily"] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}"}
            say("warn", f"Tavily search failed: {web['tavily']['error']}")
    else:
        web["tavily"] = {"ok": False, "error": "TAVILY_API_KEY not set"}
        say("warn", "TAVILY_API_KEY not set: web research falls back to DuckDuckGo")
    try:
        from ddgs import DDGS

        res = list(DDGS().text("Cummins Inc official website", max_results=3))
        assert res and "href" in res[0], f"unexpected result shape: {res[:1]}"
        web["ddgs"] = {"ok": True, "results": len(res), "fields": sorted(res[0].keys())}
        say("ok", f"DuckDuckGo search: {len(res)} results")
    except Exception as e:
        web["ddgs"] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}"}
        say("warn", f"DuckDuckGo search failed: {web['ddgs']['error']}")
    if not (web["tavily"]["ok"] or web["ddgs"]["ok"]):
        say("warn", "no web search works: web specialists will return needs_review (plan.md section 14)")
    return web


# ---------------------------------------------------------------- Ollama native API (private profile)

def ollama_chat(model: str, messages: list, feats: dict, **extra) -> dict:
    body = {"model": model, "messages": messages, "stream": False, "keep_alive": "30m",
            "options": {"num_ctx": PRIVATE_NUM_CTX}, **extra}
    if feats.get("think_param", True):
        body["think"] = False
    r = httpx.post(f"{OLLAMA}/api/chat", json=body, timeout=1800)
    if r.status_code == 400 and "think" in r.text.lower() and feats.get("think_param", True):
        feats["think_param"] = False
        body.pop("think")
        r = httpx.post(f"{OLLAMA}/api/chat", json=body, timeout=1800)
    r.raise_for_status()
    return r.json()


def speed(d: dict) -> str:
    def rate(n, ns):
        return f"{n / (ns / 1e9):.1f}" if n and ns else "?"
    return (f"prompt {d.get('prompt_eval_count', '?')} tok at {rate(d.get('prompt_eval_count'), d.get('prompt_eval_duration'))} tok/s, "
            f"output {d.get('eval_count', '?')} tok at {rate(d.get('eval_count'), d.get('eval_duration'))} tok/s, "
            f"total {d.get('total_duration', 0) / 1e9:.0f} s")


def check_private(caps: dict, long_context: bool) -> None:
    print(f"== Private profile: Ollama at {OLLAMA} (num_ctx={PRIVATE_NUM_CTX})")
    try:
        tags = [m["name"] for m in httpx.get(f"{OLLAMA}/api/tags", timeout=5).json().get("models", [])]
    except Exception as e:
        failures.append("ollama not reachable")
        say("FAIL", f"Ollama not reachable at {OLLAMA} ({type(e).__name__}). Install: curl -fsSL https://ollama.com/install.sh | sh")
        return
    present = {t.removesuffix(":latest") for t in tags} | set(tags)
    model = next((c for c in PRIVATE_CANDIDATES if c in present), None)
    if not model:
        failures.append("no private model pulled")
        say("FAIL", f"none of {PRIVATE_CANDIDATES[1:]} is pulled. Run: ollama pull {PRIVATE_CANDIDATES[1]}")
        return
    say("ok", f"private model: {model}")
    feats: dict = {}
    checks: dict = {}

    def run(name, fn, req):
        t0 = time.time()
        try:
            detail = fn()
            checks[name] = {"ok": True, "detail": detail, "seconds": round(time.time() - t0, 1)}
            say("ok", f"{name}: {detail}")
        except Exception as e:
            checks[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:600]}
            say("FAIL" if req else "warn", f"{name}: {checks[name]['error']}")
            if req:
                failures.append(f"private {name}")

    def so():
        d = ollama_chat(model, [{"role": "user", "content": "Capital of France? Give a confidence between 0 and 1. Reply in JSON."}],
                        feats, format=Capital.model_json_schema())
        out = Capital.model_validate_json(strip_json(d["message"]["content"]))
        return f"{out.city}; {speed(d)}"

    def tool_loop():
        msgs = [{"role": "user", "content": "Is part ABC-123 in stock? Use the lookup_part tool, then answer."}]
        d = ollama_chat(model, msgs, feats, tools=[LOOKUP_TOOL])
        calls = d["message"].get("tool_calls") or []
        assert calls, "no tool call"
        msgs.append(d["message"])
        for c in calls:
            msgs.append({"role": "tool", "tool_name": c["function"]["name"], "content": json.dumps(TOOL_RESULT)})
        msgs.append({"role": "user", "content": "Now give the final answer as JSON with part_number, in_stock and confidence."})
        d2 = ollama_chat(model, msgs, feats, format=PartAnswer.model_json_schema())
        out = PartAnswer.model_validate_json(strip_json(d2["message"]["content"]))
        assert out.in_stock is True, f"final answer ignored the tool result: {out}"
        return f"tool result used; {speed(d2)}"

    def long_ctx():
        filler = " ".join(f"Clause {i}: the contractor shall keep the site clean and secure at all times." for i in range(650))
        prompt = ("The access code for the substation is 7319.\n\n" + filler +
                  "\n\nQuestion: what is the access code for the substation? Reply in JSON with the field code.")
        d = ollama_chat(model, [{"role": "user", "content": prompt}], feats, format=Code.model_json_schema())
        out = Code.model_validate_json(strip_json(d["message"]["content"]))
        assert "7319" in out.code, f"got {out.code!r}: the start of the prompt was lost (num_ctx too small?)"
        return f"fact at the start of a long prompt recalled; {speed(d)}"

    run("structured_output", so, True)
    run("tool_loop_then_structured", tool_loop, False)
    if long_context:
        run("long_context", long_ctx, True)
    feats.setdefault("think_param", True)
    old = caps.get("profiles", {}).get("private", {}).get("roles", {}).get("main", {})
    if not long_context and old.get("model") == model and "long_context" in old.get("checks", {}):
        checks["long_context"] = old["checks"]["long_context"]  # keep the earlier probe result for the same model
    caps.setdefault("profiles", {})["private"] = {"provider": "ollama", "roles": {"main": {
        "provider": "ollama", "base_url": OLLAMA, "model": model, "num_ctx": PRIVATE_NUM_CTX, "features": feats, "checks": checks}}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", choices=["cloud", "private"], default="cloud")
    ap.add_argument("--no-long-context", action="store_true", help="private: skip the slow long-prompt test")
    a = ap.parse_args()
    import openai

    caps = json.loads(CAPS_PATH.read_text()) if CAPS_PATH.exists() else {}
    caps.update({"checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "openai_sdk": openai.__version__})
    if a.profile == "cloud":
        check_cloud(caps)
    else:
        check_private(caps, long_context=not a.no_long_context)
    CAPS_PATH.parent.mkdir(parents=True, exist_ok=True)
    CAPS_PATH.write_text(json.dumps(caps, indent=2))
    print(f"  wrote {CAPS_PATH.relative_to(ROOT)}")
    if failures:
        print(f"  REQUIRED checks failing: {failures}")
        sys.exit(1)


if __name__ == "__main__":
    main()
