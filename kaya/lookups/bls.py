"""BLS price-index series from data/processed/bls_series.json (built by WP-DATA).

Format: {"fetched_at", "source_url", "series": {"<id>": {"title", "points": [{"period": "YYYY-MM", "value": float}]}}}
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from kaya.lookups import missing_data, repo_root
from kaya.schemas.entities import IndexPoint


def default_path() -> Path:
    """Path of the processed BLS series file."""
    return repo_root() / "data" / "processed" / "bls_series.json"


@lru_cache(maxsize=4)
def _load(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        raise missing_data(p)
    return json.loads(p.read_text(encoding="utf-8"))


def load_series(path: str | Path | None = None) -> dict:
    """The whole series file as a dict."""
    return _load(str(path or default_path()))


def get_series(series_id: str, path: str | Path | None = None) -> list[IndexPoint]:
    """All points of one series, sorted by period. Empty list for an unknown series."""
    s = load_series(path).get("series", {}).get(series_id)
    if not s:
        return []
    pts = [IndexPoint(series_id=series_id, period=p["period"], value=float(p["value"])) for p in s.get("points", [])]
    return sorted(pts, key=lambda p: p.period)


def value_at(series_id: str, period: str, path: str | Path | None = None) -> float | None:
    """The index value for one period ("YYYY-MM"), or None when absent."""
    for p in get_series(series_id, path):
        if p.period == period:
            return p.value
    return None


def available_series(path: str | Path | None = None) -> list[tuple[str, str]]:
    """[(series_id, title)] for every series in the file."""
    return [(sid, s.get("title", "")) for sid, s in sorted(load_series(path).get("series", {}).items())]


def source_info(path: str | Path | None = None) -> dict:
    """{"fetched_at", "source_url"} of the file, for citations."""
    d = load_series(path)
    return {"fetched_at": d.get("fetched_at"), "source_url": d.get("source_url")}
