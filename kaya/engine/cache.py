"""File-per-key cache for LLM responses (plan.md section 8 item 2).

Key = sha256 of the canonical JSON of (provider, model, effort, messages, tools, output schema). Files are written
atomically (temp file + rename). KAYA_LLM_CACHE=0 disables reads and writes. KAYA_OFFLINE=1 means cache only:
a miss raises OfflineCacheMiss.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from kaya.engine import config


class OfflineCacheMiss(RuntimeError):
    """KAYA_OFFLINE=1 and the request is not in the cache."""


def canonical(obj: Any) -> str:
    """Canonical JSON: sorted keys, no whitespace, non-JSON values stringified."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def make_key(**parts: Any) -> str:
    """sha256 hex digest of the canonical JSON of the given parts."""
    return hashlib.sha256(canonical(parts).encode("utf-8")).hexdigest()


def enabled() -> bool:
    """True unless KAYA_LLM_CACHE=0."""
    return config.env_flag("KAYA_LLM_CACHE", True)


def _dir(namespace: str) -> Path:
    override = config.env("KAYA_LLM_CACHE_DIR") if namespace == "llm" else None
    return Path(override) if override else config.cache_dir() / namespace


def path_for(key: str, namespace: str = "llm") -> Path:
    """Where the entry for key lives."""
    return _dir(namespace) / key[:2] / f"{key}.json"


def get(key: str, namespace: str = "llm") -> dict | None:
    """The cached value, or None on a miss (or when the cache is disabled)."""
    if not enabled():
        return None
    p = path_for(key, namespace)
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def put(key: str, value: dict, namespace: str = "llm") -> None:
    """Store value atomically."""
    if not enabled():
        return
    write_json_atomic(path_for(key, namespace), value)


def write_json_atomic(path: Path, value: Any) -> None:
    """Write JSON to path via a temp file in the same folder and an atomic rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(value, f, ensure_ascii=False, default=str)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
