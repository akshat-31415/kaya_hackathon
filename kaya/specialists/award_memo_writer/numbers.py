"""The 'every number in the memo appears in the inputs' check (plan.md WP-A card), pure Python.

A number in generated text is supported when it equals (within half a cent) a number in the input: a numeric leaf, or a
number written inside a string leaf. Ids (`item_key`, `evidence_id`, any key ending in `_id` or `id`) are skipped so
digits inside keys do not count as data. Counts and ranks up to the number of bidders (and 0 and 1) are allowed, as are
numbers passed in as `extra` (values Python computed for the memo, such as a difference of two totals).
"""
from __future__ import annotations

import re
from typing import Any, Iterable

_NUM = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")
_IDENT = re.compile(r"\b[a-z][a-z0-9]*(?:-[a-z0-9]+){2,}\b", re.I)  # hyphenated keys such as 'ups-item03-1ab2cd'
_SKIP_KEYS = re.compile(r"(^|_)(id|ids|item_key|evidence_id|evidence_ids)$", re.I)


def parse(token: str) -> float | None:
    """'1,234.50' -> 1234.5; None when the token is not a number."""
    t = token.replace(",", "").rstrip(".")
    try:
        return float(t)
    except ValueError:
        return None


def _strip_ids(text: str) -> str:
    return _IDENT.sub(" ", text or "")


def numbers_in(text: str) -> list[float]:
    """All numbers written in a text (commas and decimals understood); digits inside item keys are ignored."""
    return [v for v in (parse(m.group(0)) for m in _NUM.finditer(_strip_ids(text))) if v is not None]


def derived_numbers(leveling: dict) -> set[float]:
    """Numbers Python may compute from a bid_leveling result: differences between leveled totals, and between a
    bidder's leveled and base total (rounded to cents)."""
    lev = {t["bidder"]: t["total"] for t in leveling.get("leveled_totals", []) if t.get("total") is not None}
    base = {t["bidder"]: t["total"] for t in leveling.get("base_totals", []) if t.get("total") is not None}
    out: set[float] = set()
    names = list(lev)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            out.add(round(abs(lev[a] - lev[b]), 2))
        if a in base:
            out.add(round(abs(lev[a] - base[a]), 2))
    return out


def allowed_numbers(obj: Any) -> set[float]:
    """Numbers present in a JSON-like input: numeric leaves and numbers inside string leaves (ids excluded)."""
    out: set[float] = set()

    def walk(o: Any, key: str = "") -> None:
        if isinstance(o, bool) or o is None:
            return
        if isinstance(o, (int, float)):
            if not _SKIP_KEYS.search(key):
                out.add(float(o))
        elif isinstance(o, str):
            if not _SKIP_KEYS.search(key):
                out.update(numbers_in(o))
        elif isinstance(o, dict):
            for k, v in o.items():
                walk(v, str(k))
        elif isinstance(o, (list, tuple)):
            for v in o:
                walk(v, key)

    walk(obj)
    return out


def unsupported_numbers(text: str, allowed: Iterable[float], n_bidders: int = 0) -> list[str]:
    """Numbers in `text` that are neither in `allowed` nor a small count or rank (0..n_bidders, and 1)."""
    allowed = list(allowed)
    bad = []
    for m in _NUM.finditer(_strip_ids(text)):
        v = parse(m.group(0))
        if v is None:
            continue
        if float(v).is_integer() and 0 <= v <= max(1, n_bidders):
            continue
        if any(abs(v - a) <= 0.005 for a in allowed):
            continue
        bad.append(m.group(0))
    return bad
