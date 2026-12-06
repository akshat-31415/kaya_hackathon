"""Deterministic core of #5 lead_time_predictor: family resolution and P10/P50/P90 construction.

The LLM only maps an item to a category label; everything numeric is computed here from reference rows
(objects with the attributes of `kaya.lookups.leadtime.LeadTimeRow`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

MIN_ROWS = 2
DISAGREE_THRESHOLD = 0.30
WIDEN = 0.15

# Reference-table category names are grouped into families by keyword. A row belongs to the family whose
# keyword occurs in its category name; an item belongs to a family by the same keyword test on its label.
FAMILY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "transformer": ("transformer",),
    "switchgear": ("switchgear",),
    "generator": ("generator", "genset"),
}


def family_of(label: str | None) -> str | None:
    """Family of a category label (or free text), or None when no known family keyword occurs."""
    text = (label or "").lower().replace("_", " ")
    hits = [fam for fam, kws in FAMILY_KEYWORDS.items() if any(k in text for k in kws)]
    # A label naming several families (e.g. "power systems and switchgear ... generator") is ambiguous.
    return hits[0] if len(hits) == 1 else None


def families_in(rows: Iterable[Any]) -> list[str]:
    """Families that have at least one row in `rows`, sorted."""
    return sorted({f for f in (family_of(r.category) for r in rows) if f})


def rows_in_family(rows: Iterable[Any], family: str) -> list[Any]:
    """Rows whose category belongs to `family`."""
    return [r for r in rows if family_of(r.category) == family]


def center(row: Any) -> float | None:
    """Single representative value of a row: its mid value, else the midpoint of low and high."""
    if row.mid_weeks is not None:
        return float(row.mid_weeks)
    if row.low_weeks is not None and row.high_weeks is not None:
        return (float(row.low_weeks) + float(row.high_weeks)) / 2
    vals = [v for v in (row.low_weeks, row.high_weeks) if v is not None]
    return float(vals[0]) if vals else None


def _as_of_key(as_of: str) -> tuple[int, int, int]:
    """Sortable (year, month-ish, day-ish) from '2025-Q2', '2024-06', '2024-04-02' or '2021'."""
    m = re.match(r"(\d{4})(?:-(?:Q(\d)|(\d{2})(?:-(\d{2}))?))?", as_of or "")
    if not m:
        return (0, 0, 0)
    y, q, mo, d = m.groups()
    month = int(mo) if mo else (int(q) * 3 if q else 0)
    return (int(y), month, int(d) if d else 0)


@dataclass
class Range:
    """A constructed lead-time range with the rows behind it."""

    p10: float
    p50: float
    p90: float
    rows: list[Any]
    widened: bool
    as_of: str
    method: str
    p50_rows: list[Any] = field(default_factory=list)


RECENT_MONTHS = 36


def _months(as_of: str) -> int:
    y, m, _ = _as_of_key(as_of)
    return y * 12 + m


def recent_rows(rows: Sequence[Any]) -> list[Any]:
    """Rows within RECENT_MONTHS of the newest row (older market conditions are not relevant); all rows when
    that would leave fewer than MIN_ROWS."""
    dated = [r for r in rows if _as_of_key(r.as_of)[0]]
    if not dated:
        return list(rows)
    newest = max(_months(r.as_of) for r in dated)
    keep = [r for r in rows if _as_of_key(r.as_of)[0] and newest - _months(r.as_of) <= RECENT_MONTHS]
    return keep if len(keep) >= MIN_ROWS else list(rows)


def build_range(rows: Sequence[Any]) -> Range | None:
    """P10/P50/P90 in weeks from reference rows, or None when fewer than MIN_ROWS usable rows.

    P50: mean of the most recent `survey_average` rows (those sharing the latest as_of); with no survey rows,
    the median of all row centers. Rows older than 36 months before the newest row are ignored. P10/P90: the minimum and maximum of every low/mid/high value in the rows,
    widened by 15% (P10 down, P90 up) when row centers disagree by more than 30% (max-min over min).
    """
    usable = recent_rows([r for r in rows if center(r) is not None])
    if len(usable) < MIN_ROWS:
        return None
    surveys = [r for r in usable if r.kind == "survey_average" and r.mid_weeks is not None]
    if surveys:
        latest = max(_as_of_key(r.as_of) for r in surveys)
        p50_rows = [r for r in surveys if _as_of_key(r.as_of) == latest]
        p50 = sum(float(r.mid_weeks) for r in p50_rows) / len(p50_rows)
        how = "P50 = mean of the most recent survey averages"
    else:
        cs = sorted(center(r) for r in usable)  # type: ignore[type-var]
        n = len(cs)
        p50 = cs[n // 2] if n % 2 else (cs[n // 2 - 1] + cs[n // 2]) / 2
        p50_rows = list(usable)
        how = "P50 = median of row centers (no survey average)"
    vals = [float(v) for r in usable for v in (r.low_weeks, r.mid_weeks, r.high_weeks) if v is not None]
    lo, hi = min(vals), max(vals)
    centers = [center(r) for r in usable]
    cmin, cmax = min(centers), max(centers)  # type: ignore[type-var]
    widened = cmin > 0 and (cmax - cmin) / cmin > DISAGREE_THRESHOLD
    if widened:
        lo, hi = lo * (1 - WIDEN), hi * (1 + WIDEN)
    p10 = min(lo, p50)
    p90 = max(hi, p50)
    as_of = max((r.as_of for r in usable), key=_as_of_key)
    method = (f"{how}; P10/P90 = min/max over {len(usable)} reference rows"
              + ("; widened 15% because sources disagree by more than 30%" if widened else ""))
    return Range(round(p10, 1), round(p50, 1), round(p90, 1), list(usable), widened, as_of, method, p50_rows)


def resolve_family(category: str | None, available: Sequence[str]) -> str | None:
    """Family for a category label if it names a known family that has data; otherwise None."""
    fam = family_of(category)
    return fam if fam in available else None
