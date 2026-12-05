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
_SKIP_KEYS = re.compile(r"(^|_)(id|ids|item_key|evidence_id|evidence_ids)$", re.I)


def parse(token: str) -> float | None:
    """'1,234.50' -> 1234.5; None when the token is not a number."""
    t = token.replace(",", "").rstrip(".")
    try:
        return float(t)
    except ValueError:
        return None


def numbers_in(text: str) -> list[float]:
    """All numbers written in a text (commas and decimals understood)."""
    return [v for v in (parse(m.group(0)) for m in _NUM.finditer(text or "")) if v is not None]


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
    for m in _NUM.finditer(text or ""):
        v = parse(m.group(0))
        if v is None:
            continue
        if float(v).is_integer() and 0 <= v <= max(1, n_bidders):
            continue
        if any(abs(v - a) <= 0.005 for a in allowed):
            continue
        bad.append(m.group(0))
    return bad
