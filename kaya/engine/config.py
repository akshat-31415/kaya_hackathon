"""Paths and settings for every Kaya module (plan.md section 6).

KAYA_HOME is the main checkout, which holds the shared runtime state (.env, .venv, runs/, .cache/). It resolves in
this order: the KAYA_HOME environment variable; the parent of `git rev-parse --git-common-dir` (so a worktree finds
the main checkout); the repository root of this package. Settings load from the environment first, then
`./.kaya-local.env` (per-worktree, e.g. the ledger tag), then `$KAYA_HOME/.env`; earlier sources win.
Nothing else in the code base reads .env.
"""
from __future__ import annotations

import json
import os
import subprocess
from functools import lru_cache
from pathlib import Path

_LOADED = False


def repo_root() -> Path:
    """Root of the code checkout this package was imported from (holds config/, data/, evals/)."""
    return Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def _git_home() -> Path | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=repo_root(), capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0 or not out.stdout.strip():
        return None
    return Path(out.stdout.strip()).parent


def home() -> Path:
    """KAYA_HOME: the main checkout that holds .env, .venv, runs/ and .cache/."""
    env = os.environ.get("KAYA_HOME", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return _git_home() or repo_root()


def load_env() -> None:
    """Load ./.kaya-local.env then $KAYA_HOME/.env without overriding variables already set. Idempotent."""
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    if os.environ.get("KAYA_NO_DOTENV") == "1":  # tests: never read the real .env
        return
    try:
        from dotenv import load_dotenv
    except ImportError:  # python-dotenv is in requirements; tolerate its absence
        return
    for path in (Path.cwd() / ".kaya-local.env", repo_root() / ".kaya-local.env", home() / ".env"):
        if path.is_file():
            load_dotenv(path, override=False)


def env(name: str, default: str | None = None) -> str | None:
    """A setting from the environment (after load_env); blank values count as unset."""
    load_env()
    val = os.environ.get(name)
    return default if val is None or val.strip() == "" else val.strip()


def env_int(name: str, default: int | None = None) -> int | None:
    """An integer setting, or the default when unset or malformed."""
    val = env(name)
    try:
        return int(val) if val is not None else default
    except ValueError:
        return default


def env_flag(name: str, default: bool = False) -> bool:
    """A boolean setting: 1/true/yes/on are true."""
    val = env(name)
    return default if val is None else val.lower() in ("1", "true", "yes", "on")


def profile() -> str:
    """Active deployment profile: 'cloud' (default) or 'private'."""
    p = (env("KAYA_PROFILE", "cloud") or "cloud").lower()
    return "private" if p == "private" else "cloud"


def offline() -> bool:
    """KAYA_OFFLINE=1: LLM calls are served from the cache (or the test FakeLLM) only."""
    return env_flag("KAYA_OFFLINE")


def runs_dir() -> Path:
    """$KAYA_HOME/runs (override with KAYA_RUNS_DIR, used by tests)."""
    p = Path(env("KAYA_RUNS_DIR") or home() / "runs")
    p.mkdir(parents=True, exist_ok=True)
    return p


def cache_dir() -> Path:
    """$KAYA_HOME/.cache (override with KAYA_CACHE_DIR, used by tests)."""
    p = Path(env("KAYA_CACHE_DIR") or home() / ".cache")
    p.mkdir(parents=True, exist_ok=True)
    return p


def data_dir() -> Path:
    """The committed data/ folder of this checkout."""
    return repo_root() / "data"


def evals_dir(split: str) -> Path:
    """Case folder for a split. Held-out cases live only in $KAYA_HOME (gitignored, absent from worktrees)."""
    if split == "heldout":
        return home() / "evals" / "heldout"
    return repo_root() / "evals" / split


def ledger_tag() -> str:
    """The work-package tag written to the ledger (from .kaya-local.env)."""
    return env("KAYA_LEDGER_TAG", "untagged") or "untagged"


def max_input_tokens() -> int:
    """Input budget per LLM call, estimated as characters / 4 (plan.md section 8 item 5)."""
    default = 8000 if profile() == "private" else 60000
    return env_int("KAYA_MAX_INPUT_TOKENS", default) or default


def capabilities_path() -> Path:
    """config/capabilities.json of this checkout (KAYA_CAPABILITIES overrides, used by tests)."""
    return Path(env("KAYA_CAPABILITIES") or repo_root() / "config" / "capabilities.json")


def capabilities() -> dict:
    """The provider configuration written by scripts/api_check.py (empty dict if missing)."""
    path = capabilities_path()
    if not path.is_file():
        return {}
    return json.loads(path.read_text())


def pricing() -> dict:
    """config/pricing.yaml: paid list prices per 1M tokens, keyed '<provider>:<model>'."""
    import yaml

    path = repo_root() / "config" / "pricing.yaml"
    if not path.is_file():
        return {}
    return yaml.safe_load(path.read_text()) or {}


def settings() -> dict:
    """config/settings.yaml: engine defaults (timeouts, retry delays)."""
    import yaml

    path = repo_root() / "config" / "settings.yaml"
    if not path.is_file():
        return {}
    return yaml.safe_load(path.read_text()) or {}
