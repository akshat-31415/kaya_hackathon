"""Deterministic numeric comparison of a found value against a requirement, with unit conversion.

Local equivalent written by WP-E on top of kaya.lookups.units (the shared one is being written in WP-B's
submittal_compliance/compare.py; dedupe once it is on main).
"""
from __future__ import annotations

import re

from kaya.lookups import units

REL_EQ = 0.01      # "eq": found within 1 % of the required value
EPS = 1e-9


def parse_number(s: object) -> float | None:
    """First number in a string or number ("1,250" -> 1250.0, "+/- 0.5" -> 0.5); None when there is none."""
    if isinstance(s, bool):
        return None
    if isinstance(s, (int, float)):
        return float(s)
    m = re.search(r"\d+(?:,\d{3})*(?:\.\d+)?|\.\d+", str(s or ""))
    return float(m.group(0).replace(",", "")) if m else None


def is_numeric_requirement(comparator: str | None, value: str | None) -> bool:
    """True when Python can decide this requirement (a numeric comparator with a numeric value)."""
    return comparator in ("min", "max", "eq", "range") and parse_number(value) is not None


_WORD_UNITS = {"min": "minute", "mins": "minute", "minute": "minute", "minutes": "minute", "hr": "hour",
               "hrs": "hour", "h": "hour", "hour": "hour", "hours": "hour", "yr": "year", "yrs": "year",
               "year": "year", "years": "year", "sec": "second", "s": "second", "second": "second",
               "seconds": "second", "day": "day", "days": "day", "month": "month", "months": "month"}


def _word_unit(u: str) -> str:
    """Canonical spelling for units outside the units table (minutes, years, data points ...)."""
    t = re.sub(r"[^a-z0-9 ]", "", u.lower()).strip()
    return _WORD_UNITS.get(t, t.rstrip("s"))


def _to_requirement_unit(found: float, found_unit: str | None, req_unit: str | None) -> float | None:
    """Express the found value in the requirement's unit; None when the units cannot be compared."""
    fu, ru = (found_unit or "").strip(), (req_unit or "").strip()
    if not fu or not ru:
        return found  # a missing unit is taken to be the requirement's unit
    nf, nr = units.normalize_unit(fu), units.normalize_unit(ru)
    if nf is not None and nr is not None:
        try:
            return units.convert(found, nf, nr)
        except ValueError:
            return None
    # units outside the table (years, data points): equal after trimming plural and case
    return found if _word_unit(fu) == _word_unit(ru) else None


def compare(comparator: str, req_value: str | None, req_unit: str | None, req_max: str | None,
            found_value: str | None, found_unit: str | None) -> str:
    """"meets", "falls_short" or "unknown" for a numeric requirement, decided by arithmetic only."""
    req, found = parse_number(req_value), parse_number(found_value)
    if req is None or found is None:
        return "unknown"
    found = _to_requirement_unit(found, found_unit, req_unit)
    if found is None:
        return "unknown"
    if comparator == "min":
        return "meets" if found >= req - EPS else "falls_short"
    if comparator == "max":
        return "meets" if found <= req + EPS else "falls_short"
    if comparator == "eq":
        return "meets" if abs(found - req) <= max(abs(req) * REL_EQ, EPS) else "falls_short"
    if comparator == "range":
        hi = parse_number(req_max)
        if hi is None:
            return "unknown"
        return "meets" if req - EPS <= found <= hi + EPS else "falls_short"
    return "unknown"


def margin(req_value: str | None, req_unit: str | None, found_value: str | None, found_unit: str | None) -> float | None:
    """found / required after unit conversion (None when it cannot be computed or the requirement is zero)."""
    req, found = parse_number(req_value), parse_number(found_value)
    if req is None or found is None or req == 0:
        return None
    found = _to_requirement_unit(found, found_unit, req_unit)
    return None if found is None else found / req


_PAIR = re.compile(r"(?<![A-Za-z0-9.\-])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(°\s?[CF]|%|[A-Za-z][A-Za-z.]*)?")


def number_unit_pairs(text: str) -> list[tuple[str, str | None]]:
    """Numbers in free text with the unit word that follows them: [("400", "kW"), ("95.8", "%")]."""
    return [(m.group(1).replace(",", ""), (m.group(2) or "").replace(" ", "") or None) for m in _PAIR.finditer(text or "")]


def _same_unit(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    na, nb = units.normalize_unit(a), units.normalize_unit(b)
    if na and nb:
        return units.same_dimension(na, nb)
    return _word_unit(a) == _word_unit(b)


def resolve_found(req_unit: str | None, found_value: str | None, found_unit: str | None,
                  quote: str | None) -> tuple[str | None, str | None]:
    """Clean up what the model returned: split "400 kW" into value and unit, and when the value is missing take the
    one number in the quote that carries the requirement's unit (None when it is not unique)."""
    val = (found_value or "").strip()
    unit = (found_unit or "").strip() or None
    if val:
        pairs = number_unit_pairs(val)
        if pairs:
            val, u = pairs[0]
            unit = unit or u
        if unit is None:
            unit = next((u for n, u in number_unit_pairs(quote or "") if parse_number(n) == parse_number(val)), None)
        return val, unit
    cands = [(n, u) for n, u in number_unit_pairs(quote or "") if _same_unit(u, req_unit)]
    if len(cands) == 1:
        return cands[0]
    return None, None
