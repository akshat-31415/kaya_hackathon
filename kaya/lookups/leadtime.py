"""Lead-time reference rows from data/processed/lead_time_reference.csv (built by WP-DATA).

Columns: category, low_weeks, mid_weeks, high_weeks, as_of, source_url, quote, kind. Numeric columns may be blank.
"""
from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from kaya.lookups import missing_data, repo_root


@dataclass(frozen=True)
class LeadTimeRow:
    """One reference row; `row` is the 1-based data row (header excluded) for evidence locators."""

    row: int
    category: str
    low_weeks: float | None
    mid_weeks: float | None
    high_weeks: float | None
    as_of: str
    source_url: str
    quote: str
    kind: str


def default_path() -> Path:
    """Path of the processed lead-time reference table."""
    return repo_root() / "data" / "processed" / "lead_time_reference.csv"


def _num(v: str | None) -> float | None:
    v = (v or "").strip()
    if not v:
        return None
    try:
        return float(v.replace(",", ""))
    except ValueError:
        return None


@lru_cache(maxsize=4)
def _load(path: str) -> tuple[LeadTimeRow, ...]:
    p = Path(path)
    if not p.exists():
        raise missing_data(p)
    rows = []
    with open(p, encoding="utf-8", newline="") as fh:
        for i, d in enumerate(csv.DictReader(fh), start=1):
            rows.append(LeadTimeRow(
                row=i, category=(d.get("category") or "").strip(), low_weeks=_num(d.get("low_weeks")),
                mid_weeks=_num(d.get("mid_weeks")), high_weeks=_num(d.get("high_weeks")),
                as_of=(d.get("as_of") or "").strip(), source_url=(d.get("source_url") or "").strip(),
                quote=(d.get("quote") or "").strip(), kind=(d.get("kind") or "").strip()))
    return tuple(rows)


def _norm_url(u: str) -> str:
    return u.strip().rstrip("/")


def excluded_urls() -> set[str]:
    """Source URLs dropped for this call, from KAYA_LEADTIME_EXCLUDE_URLS (comma-separated; read at call time
    so the eval harness can leave one source out per case)."""
    raw = os.environ.get("KAYA_LEADTIME_EXCLUDE_URLS", "")
    return {_norm_url(u) for u in raw.split(",") if u.strip()}


def load_rows(path: str | Path | None = None) -> list[LeadTimeRow]:
    """All reference rows, minus rows whose source_url is in KAYA_LEADTIME_EXCLUDE_URLS."""
    skip = excluded_urls()
    return [r for r in _load(str(path or default_path())) if _norm_url(r.source_url) not in skip]


def rows_for(category: str, path: str | Path | None = None) -> list[LeadTimeRow]:
    """Rows of one category (exact, case-insensitive)."""
    c = category.strip().lower()
    return [r for r in load_rows(path) if r.category.lower() == c]


def categories(path: str | Path | None = None) -> list[str]:
    """Distinct categories, sorted."""
    return sorted({r.category for r in load_rows(path) if r.category})
