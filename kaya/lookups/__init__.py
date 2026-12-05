"""Deterministic data access: screening lists, BLS series, lead-time reference table, units."""
from __future__ import annotations

from pathlib import Path


def repo_root() -> Path:
    """Repository (or worktree) root: from kaya.engine.config when available, else relative to this file."""
    try:
        from kaya.engine import config  # type: ignore[attr-defined]

        fn = getattr(config, "repo_root", None)
        if callable(fn):
            return Path(fn())
    except Exception:  # config not written yet, or import error: fall back
        pass
    return Path(__file__).resolve().parents[2]


def missing_data(path: Path, owner: str = "WP-DATA") -> FileNotFoundError:
    """A clear error for a data file that has not been produced yet."""
    return FileNotFoundError(f"data file not found: {path} (produced by {owner}; run its build step or pass path=...)")
