"""Usage ledger, cross-process rate limiter, per-WP request caps and circuit breaker (plan.md section 8 items 1, 3).

All shared state lives under $KAYA_HOME/runs/ and is guarded by filelocks, so parallel subagents and eval
processes see the same counts:
- ledger.jsonl: one line per real LLM call (and per web search);
- limiter.json: call timestamps per model for the last minute, per-quota-day counts per model and per tag;
- health.json: circuit-breaker state per provider model.
Quota days start at 08:00 UTC (Gemini resets at midnight Pacific). Failed attempts count against the limits.
"""
from __future__ import annotations

import json
import re
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from filelock import FileLock

from kaya.engine import config
from kaya.engine.cache import write_json_atomic


class QuotaExceeded(RuntimeError):
    """A daily limit or the work package's request cap is used up."""


class TagCapExceeded(QuotaExceeded):
    """This work package used its share of main-role requests (KAYA_TAG_MAX_REQUESTS); never failed over."""


class LimiterTimeout(RuntimeError):
    """No rate-limit slot became free within the allowed wait."""


def _settings(section: str) -> dict:
    return config.settings().get(section, {})


def now_iso() -> str:
    """Current UTC time, ISO-8601 with a Z suffix."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def quota_day(ts: float | None = None) -> str:
    """Quota-day id (YYYY-MM-DD); a quota day starts at 08:00 UTC."""
    hour = int(_settings("llm").get("quota_day_start_utc_hour", 8))
    dt = datetime.fromtimestamp(ts if ts is not None else time.time(), timezone.utc) - timedelta(hours=hour)
    return dt.strftime("%Y-%m-%d")


@contextmanager
def _locked_json(name: str) -> Iterator[dict]:
    """Read-modify-write a JSON state file under its filelock."""
    path = config.runs_dir() / name
    with FileLock(str(path) + ".lock", timeout=60):
        try:
            state = json.loads(path.read_text()) if path.is_file() else {}
        except json.JSONDecodeError:
            state = {}
        yield state
        write_json_atomic(path, state)


def _read_json(name: str) -> dict:
    path = config.runs_dir() / name
    try:
        return json.loads(path.read_text()) if path.is_file() else {}
    except (OSError, json.JSONDecodeError):
        return {}


# ------------------------------------------------------------------ ledger

def ledger_path() -> Path:
    """$KAYA_HOME/runs/ledger.jsonl."""
    return config.runs_dir() / "ledger.jsonl"


def append(entry: dict) -> None:
    """Append one usage record (ts and tag added when missing)."""
    entry = {"ts": now_iso(), "tag": config.ledger_tag(), **entry}
    path = ledger_path()
    with FileLock(str(path) + ".lock", timeout=60):
        with path.open("a") as f:
            f.write(json.dumps(entry, default=str) + "\n")


def read_ledger(since_quota_day: str | None = None) -> list[dict]:
    """All ledger records, optionally only those from the given quota day onwards."""
    path = ledger_path()
    if not path.is_file():
        return []
    out = []
    for line in path.read_text().splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if since_quota_day:
            try:
                ts = datetime.strptime(rec.get("ts", ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if quota_day(ts.timestamp()) < since_quota_day:
                continue
        out.append(rec)
    return out


def est_cost(provider: str, model: str, input_tokens: int, output_tokens: int) -> float | None:
    """Cost at the provider's paid list price (config/pricing.yaml); None when unknown."""
    models = config.pricing().get("models", {}) or {}
    price = models.get(f"{provider}:{model}") or models.get(f"{provider}:*")
    if not price:
        return None
    return round(input_tokens / 1e6 * float(price["input"]) + output_tokens / 1e6 * float(price["output"]), 6)


# ------------------------------------------------------------------ limiter

def model_key(provider: str, model: str) -> str:
    """Key used for limits and circuit state."""
    return f"{provider}:{model}"


def _rpm(entry: dict) -> int:
    over = config.env_int(f"KAYA_RPM_{entry['provider'].upper()}")
    return int(over or entry.get("rpm") or 8)


def _rpd(entry: dict, learned: int | None) -> int:
    over = config.env_int(f"KAYA_RPD_{entry['provider'].upper()}")
    if over:
        return over
    if entry.get("rpd"):
        return int(entry["rpd"])
    if learned:
        return learned
    return int(_settings("llm").get("rpd_default", 1000))


def tag_cap() -> int | None:
    """KAYA_TAG_MAX_REQUESTS: this work package's share of the main model's daily quota."""
    return config.env_int("KAYA_TAG_MAX_REQUESTS")


def acquire(entry: dict, role: str, deadline: float | None = None) -> None:
    """Wait for a rate-limit slot for this model and record the attempt (failed attempts count too).

    Every attempt of a main-role request counts against the tag's cap, whatever the provider (failover included).
    Raises TagCapExceeded when the tag's cap is used up, QuotaExceeded when the model's daily limit is, and
    LimiterTimeout when no slot frees within the wait limit or the run deadline.
    """
    key = model_key(entry["provider"], entry["model"])
    tag = config.ledger_tag()
    cap = tag_cap() if role == "main" else None
    max_wait = float(_settings("llm").get("limiter_wait_s", 120))
    give_up = time.time() + max_wait
    if deadline is not None:
        give_up = min(give_up, time.time() + max(0.0, deadline - time.monotonic()))
    while True:
        now = time.time()
        day = quota_day(now)
        with _locked_json("limiter.json") as st:
            if st.get("day") != day:
                st.clear()
                st["day"] = day
            m = st.setdefault("models", {}).setdefault(key, {"recent": [], "today": 0})
            m["recent"] = [t for t in m["recent"] if now - t < 60]
            rpm = _rpm(entry)
            if m.get("penalty_until", 0) > now:
                rpm = max(1, rpm // 2)
            if m["today"] >= _rpd(entry, m.get("learned_rpd")):
                raise QuotaExceeded(f"daily limit reached for {key} ({m['today']} calls this quota day)")
            tags = st.setdefault("tags", {})
            if cap is not None and tags.get(tag, 0) >= cap:
                raise TagCapExceeded(f"request cap reached for tag {tag} ({cap} main calls this quota day)")
            if len(m["recent"]) < rpm:
                m["recent"].append(now)
                m["today"] += 1
                if role == "main":
                    tags[tag] = tags.get(tag, 0) + 1
                return
            wait = 60 - (now - min(m["recent"])) + 0.2
        if time.time() + wait > give_up:
            raise LimiterTimeout(f"no rate-limit slot for {key} within the wait limit")
        time.sleep(min(wait, 5.0))


def penalize(entry: dict, minutes: float = 10) -> None:
    """After a 429: halve this model's RPM for a while."""
    key = model_key(entry["provider"], entry["model"])
    with _locked_json("limiter.json") as st:
        m = st.setdefault("models", {}).setdefault(key, {"recent": [], "today": 0})
        m["penalty_until"] = time.time() + minutes * 60


def learn_daily_limit(entry: dict, message: str) -> None:
    """After a 429 that names a daily quota: remember the limit (from the message, else today's count)."""
    key = model_key(entry["provider"], entry["model"])
    m_lim = re.search(r"limit:\s*(\d+)", message)
    with _locked_json("limiter.json") as st:
        m = st.setdefault("models", {}).setdefault(key, {"recent": [], "today": 0})
        learned = int(m_lim.group(1)) if m_lim else m.get("today", 0)
        m["learned_rpd"] = max(1, min(learned, m.get("today", learned) or learned))
        m["today"] = max(m.get("today", 0), m["learned_rpd"])


def limiter_state() -> dict:
    """Snapshot of limiter.json (for `kaya quota`)."""
    return _read_json("limiter.json")


# ------------------------------------------------------------------ circuit breaker

def circuit_allows(provider: str, model: str) -> bool:
    """False while this model's circuit is open. After the cool-down exactly one caller gets a probe request
    (the circuit stays closed to others for 60 s while it runs); its success closes the circuit, its failure
    re-opens it with a doubled cool-down."""
    key = model_key(provider, model)
    st = _read_json("health.json").get(key)
    if not st or (st.get("failures", 0) < int(_settings("circuit").get("failures_to_open", 3))
                  and st.get("open_until", 0) <= time.time()):
        return True
    if st.get("open_until", 0) > time.time():
        return False
    with _locked_json("health.json") as hs:
        s = hs.get(key, {})
        if s.get("open_until", 0) > time.time():
            return False
        s["open_until"] = time.time() + 60  # probe window: only this caller tries
        hs[key] = s
    return True


def record_success(provider: str, model: str) -> None:
    """A good response closes the circuit and resets the cool-down."""
    key = model_key(provider, model)
    with _locked_json("health.json") as st:
        st[key] = {"failures": 0, "open_until": 0, "cooldown": 0, "last_ok": now_iso()}


def record_failure(provider: str, model: str, reason: str) -> None:
    """Count a failure; 3 in a row open the circuit for 2 minutes, doubling up to 30 minutes."""
    cs = _settings("circuit")
    key = model_key(provider, model)
    with _locked_json("health.json") as st:
        s = st.setdefault(key, {"failures": 0, "open_until": 0, "cooldown": 0})
        s["failures"] = s.get("failures", 0) + 1
        s["last_error"] = reason[:300]
        s["last_error_at"] = now_iso()
        if s["failures"] >= int(cs.get("failures_to_open", 3)):
            prev = s.get("cooldown", 0)
            cool = min(prev * 2 if prev else float(cs.get("cooldown_s", 120)), float(cs.get("max_cooldown_s", 1800)))
            s["cooldown"] = cool
            s["open_until"] = time.time() + cool


def open_circuit(provider: str, model: str, seconds: float, reason: str) -> None:
    """Open a circuit immediately (e.g. daily quota exhausted)."""
    key = model_key(provider, model)
    with _locked_json("health.json") as st:
        s = st.setdefault(key, {"failures": 0, "open_until": 0, "cooldown": 0})
        s["open_until"] = time.time() + seconds
        s["last_error"] = reason[:300]
        s["last_error_at"] = now_iso()


def health_state() -> dict:
    """Snapshot of health.json (for `kaya quota`)."""
    return _read_json("health.json")


# ------------------------------------------------------------------ searches

def count_search(provider: str) -> None:
    """Record one web search (Tavily or ddgs) in the ledger."""
    append({"kind": "search", "provider": provider, "status": "ok"})


def searches_this_month(provider: str = "tavily") -> int:
    """Web searches by provider in the current calendar month (UTC)."""
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    return sum(1 for r in read_ledger() if r.get("kind") == "search" and r.get("provider") == provider
               and str(r.get("ts", "")).startswith(month))
