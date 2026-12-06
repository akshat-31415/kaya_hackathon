"""Deterministic comparison of a submitted value against a spec requirement (plan.md 13, WP-B).

Pure Python, no model calls: parses numbers, converts units (kaya.lookups.units plus time units defined here) and
applies the comparator (eq, min, max, range). Shared with #9 product_equivalents_finder.

compare(...) returns a Comparison whose status is "complies", "deviates" or "indeterminate" (the numbers or units
could not be compared, so a person or the text judge must decide).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from kaya.lookups import units

EQ_REL_TOL = 0.02  # eq: within 2% (covers metric/inch rounding in dual-unit spec text)
CMP_REL_TOL = 1e-9  # min/max/range: exact apart from float noise

# time units -> (dimension, factor to seconds); "working days" is its own dimension (no conversion to calendar days)
_TIME: dict[str, tuple[str, float]] = {
    "second": ("time", 1.0), "minute": ("time", 60.0), "hour": ("time", 3600.0), "day": ("time", 86400.0),
    "week": ("time", 7 * 86400.0), "month": ("time", 31556952.0 / 12), "year": ("time", 31556952.0),
    "working day": ("working_time", 86400.0),
}
_TIME_ALIASES = {
    "s": "second", "sec": "second", "secs": "second", "seconds": "second", "second": "second",
    "min": "minute", "mins": "minute", "minutes": "minute", "minute": "minute",
    "h": "hour", "hr": "hour", "hrs": "hour", "hours": "hour", "hour": "hour",
    "d": "day", "days": "day", "day": "day", "calendar day": "day", "calendar days": "day",
    "wk": "week", "wks": "week", "weeks": "week", "week": "week",
    "mo": "month", "mos": "month", "months": "month", "month": "month",
    "yr": "year", "yrs": "year", "years": "year", "year": "year",
    "working day": "working day", "working days": "working day", "business day": "working day",
    "business days": "working day",
}
_NUM_RE = re.compile(r"[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|[-+]?\d+(?:\.\d+)?|[-+]?\.\d+")


@dataclass
class Comparison:
    """Outcome of comparing one submitted value with one requirement."""

    status: str  # complies | deviates | indeterminate
    note: str
    spec_num: float | None = None
    submitted_num: float | None = None  # in the spec's unit when a conversion was possible
    unit: str | None = None


def parse_number(text: object) -> float | None:
    """First number in a string or number ("1,000" -> 1000.0, "+/-1.0%" -> 1.0). None when there is none."""
    if isinstance(text, bool):
        return None
    if isinstance(text, (int, float)):
        return float(text)
    t = str(text or "")
    m = _NUM_RE.search(t)
    if not m:
        return None
    v = float(m.group(0).replace(",", ""))
    return abs(v) if re.search(r"±|\+\s*/\s*-|\+-", t) else v


def split_value_unit(text: object) -> tuple[float | None, str | None]:
    """"1000 kWe" -> (1000.0, "kWe"); "75 mm (3 in)" -> (75.0, "mm"). Unit is None when absent."""
    s = str(text or "").strip()
    m = _NUM_RE.search(s)
    if not m:
        return None, None
    rest = re.sub(r"\(.*", "", s[m.end():]).strip(" .,;:/")
    rest = re.sub(r"^(?:-|of)\s*", "", rest)
    return float(m.group(0).replace(",", "")), (rest or None)


def _time_unit(u: str | None) -> str | None:
    if not u:
        return None
    return _TIME_ALIASES.get(re.sub(r"\s+", " ", u.strip().lower()).rstrip("."))


def _bare(u: str | None) -> str:
    """Unit text for an equality fallback: lower case, plural 's' stripped."""
    t = re.sub(r"[^a-z%°]+", " ", (u or "").lower()).strip()
    return t[:-1] if t.endswith("s") and len(t) > 3 else t


def convert_to(value: float, from_unit: str | None, to_unit: str | None) -> tuple[float | None, str]:
    """Convert value between units. Returns (converted or None, note).

    Missing unit on either side: the number is used as is, with a note. Unknown or incompatible units: None.
    """
    if not from_unit or not to_unit:
        return value, "unit not stated on one side; numbers compared as given"
    ft, tt = _time_unit(from_unit), _time_unit(to_unit)
    if ft and tt:
        (fd, ff), (td, tf) = _TIME[ft], _TIME[tt]
        if fd != td:
            return None, f"units {from_unit!r} and {to_unit!r} are not comparable"
        return value * ff / tf, ""
    nf, nt = units.normalize_unit(from_unit), units.normalize_unit(to_unit)
    if nf and nt:
        if not units.same_dimension(nf, nt):
            return None, f"units {from_unit!r} and {to_unit!r} measure different quantities"
        return units.convert(value, nf, nt), ""
    if _bare(from_unit) == _bare(to_unit):
        return value, ""
    return None, f"units {from_unit!r} and {to_unit!r} are not comparable"


def _ge(a: float, b: float) -> bool:
    return a >= b - abs(b) * CMP_REL_TOL - 1e-12


def _le(a: float, b: float) -> bool:
    return a <= b + abs(b) * CMP_REL_TOL + 1e-12


def compare(comparator: str, spec_value: object, spec_unit: str | None, submitted_value: object,
            submitted_unit: str | None = None, spec_value_max: object = None,
            submitted_value_max: object = None) -> Comparison:
    """Compare a submitted value with a requirement.

    comparator: eq (within EQ_REL_TOL), min (submitted >= spec), max (submitted <= spec), range (spec_value <=
    submitted <= spec_value_max). When the submittal states a span (submitted_value_max), min is judged on its low
    end, max on its high end, and eq/range need both ends to satisfy the requirement.
    """
    spec_n = parse_number(spec_value)
    sub_n, inline_unit = split_value_unit(submitted_value) if isinstance(submitted_value, str) else (
        parse_number(submitted_value), None)
    sub_unit = submitted_unit or inline_unit
    if comparator == "text" or spec_n is None:
        return Comparison("indeterminate", "not a numeric requirement")
    if sub_n is None:
        return Comparison("indeterminate", "no numeric submitted value")
    sub_hi = parse_number(submitted_value_max) if submitted_value_max not in (None, "") else None
    spec_hi = parse_number(spec_value_max) if spec_value_max not in (None, "") else None
    notes: list[str] = []
    lo, note = convert_to(sub_n, sub_unit, spec_unit)
    hi = None
    if sub_hi is not None:
        hi, note2 = convert_to(sub_hi, sub_unit, spec_unit)
        note = note or note2
    if lo is None:
        return Comparison("indeterminate", note, spec_n, None, spec_unit)
    if note:
        notes.append(note)
    if hi is not None and hi < lo:
        lo, hi = hi, lo
    top = hi if hi is not None else lo

    def eq_ok(x: float) -> bool:
        return abs(x - spec_n) <= max(abs(spec_n) * EQ_REL_TOL, 1e-9)

    if comparator == "min":
        ok = _ge(lo, spec_n)
    elif comparator == "max":
        ok = _le(top, spec_n)
    elif comparator == "range":
        if spec_hi is None:
            return Comparison("indeterminate", "range requirement without an upper bound", spec_n, lo, spec_unit)
        a, b = sorted((spec_n, spec_hi))
        ok = _ge(lo, a) and _le(top, b)
    elif comparator == "eq":
        ok = eq_ok(lo) and eq_ok(top)
    else:
        return Comparison("indeterminate", f"unknown comparator {comparator!r}", spec_n, lo, spec_unit)
    shown = f"{_fmt(lo)}" + (f"-{_fmt(top)}" if hi is not None else "")
    u = f" {spec_unit}" if spec_unit else ""
    req = {"eq": "=", "min": ">=", "max": "<=", "range": f"in [{_fmt(spec_n)}, {_fmt(spec_hi)}]"}[comparator]
    detail = f"submitted {shown}{u} {'meets' if ok else 'fails'} requirement {req}" + (
        f" {_fmt(spec_n)}{u}" if comparator != "range" else u)
    return Comparison("complies" if ok else "deviates", "; ".join([detail] + notes), spec_n, lo, spec_unit)


def _fmt(x: float | None) -> str:
    return "?" if x is None else f"{x:.6g}"
