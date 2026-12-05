"""Shared scoring helpers for evals/scorers/<id>.py (plan.md section 10.3).

All functions are pure and deterministic. Conventions:
- precision with no predictions and recall with no gold items are 1.0 only when both sides are empty;
  otherwise an empty side gives 0.0 for the ratio that divides by it.
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from rapidfuzz import fuzz

_NUM_RE = re.compile(r"^[-+]?(\d+(\.\d*)?|\.\d+)([eE][-+]?\d+)?$")


def prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    """Precision, recall and F1 from counts. Empty gold and empty prediction (all zero) scores 1.0."""
    if tp == 0 and fp == 0 and fn == 0:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def set_prf(gold: Iterable[Any], pred: Iterable[Any]) -> dict[str, float]:
    """Precision, recall and F1 of two sets of hashable items (duplicates are ignored)."""
    g, p = set(gold), set(pred)
    tp = len(g & p)
    out = prf(tp, len(p - g), len(g - p))
    out.update({"tp": tp, "fp": len(p - g), "fn": len(g - p)})
    return out


def macro_f1(gold_labels: Sequence[Any], pred_labels: Sequence[Any], labels: Sequence[Any] | None = None) -> float:
    """Macro-averaged F1 over labels for aligned gold/pred label lists.

    `labels` defaults to the labels that occur in gold. A label absent from both gold and pred
    scores 1.0 (nothing to find, nothing wrongly predicted).
    """
    if len(gold_labels) != len(pred_labels):
        raise ValueError("gold_labels and pred_labels must have the same length")
    labs = list(labels) if labels is not None else sorted(set(gold_labels), key=str)
    if not labs:
        return 1.0
    scores = []
    for lab in labs:
        tp = sum(1 for g, p in zip(gold_labels, pred_labels) if g == lab and p == lab)
        fp = sum(1 for g, p in zip(gold_labels, pred_labels) if g != lab and p == lab)
        fn = sum(1 for g, p in zip(gold_labels, pred_labels) if g == lab and p != lab)
        scores.append(prf(tp, fp, fn)["f1"])
    return sum(scores) / len(scores)


def within_pct(found: float | None, expected: float | None, pct: float) -> bool:
    """True when found is within pct percent of expected (pct=2 means 2%). Expected 0 needs found 0."""
    if found is None or expected is None:
        return False
    if expected == 0:
        return abs(found) <= 1e-9
    return abs(found - expected) <= abs(expected) * pct / 100.0


def coverage(values: Sequence[float], lows: Sequence[float], highs: Sequence[float]) -> float:
    """Share of values v[i] with lows[i] <= v[i] <= highs[i]. Empty input gives 0.0."""
    if not (len(values) == len(lows) == len(highs)):
        raise ValueError("values, lows and highs must have the same length")
    if not values:
        return 0.0
    hits = sum(1 for v, lo, hi in zip(values, lows, highs) if v is not None and lo <= v <= hi)
    return hits / len(values)


def normalize_value(s: Any) -> str:
    """Lower-case, unify quotes and dashes, collapse whitespace, strip and drop a trailing period."""
    if s is None:
        return ""
    t = str(s).lower()
    t = (t.replace("‘", "'").replace("’", "'").replace("“", '"').replace("”", '"')
         .replace("–", "-").replace("—", "-").replace("−", "-").replace(" ", " "))
    t = re.sub(r"\s+", " ", t).strip()
    return t[:-1].rstrip() if t.endswith(".") else t


def _as_number(s: Any) -> float | None:
    """Parse a plain numeric string (thousands commas allowed); None if it is not purely a number."""
    if isinstance(s, bool):
        return None
    if isinstance(s, (int, float)):
        return float(s)
    t = normalize_value(s).replace(",", "")
    return float(t) if _NUM_RE.match(t) else None


def values_equal(a: Any, b: Any) -> bool:
    """Numeric equality (tolerance 1e-6) when both are numbers or numeric strings, else normalised string equality."""
    na, nb = _as_number(a), _as_number(b)
    if na is not None and nb is not None:
        return math.isclose(na, nb, rel_tol=1e-9, abs_tol=1e-6)
    return normalize_value(a) == normalize_value(b)


def fuzzy_match(a: Any, b: Any, threshold: float = 85) -> bool:
    """True when rapidfuzz token_set_ratio of the normalised strings is >= threshold. Empty strings never match."""
    na, nb = normalize_value(a), normalize_value(b)
    if not na or not nb:
        return False
    return fuzz.token_set_ratio(na, nb) >= threshold


def match_pairs(
    gold: Sequence[Any],
    pred: Sequence[Any],
    key_fn: Callable[[Any], Any],
    sim_fn: Callable[[Any, Any], float] | None = None,
) -> tuple[list[tuple[Any, Any]], list[Any], list[Any]]:
    """Greedy one-to-one matching of gold and pred items.

    Without sim_fn, items match when key_fn(gold) == key_fn(pred) (first unused pred wins).
    With sim_fn(gold, pred) -> score (0 = no match), all pairs with equal keys (or all pairs when
    key_fn returns None) are ranked by score, best first, and taken greedily.
    Returns (matched (gold, pred) pairs, unmatched gold, unmatched pred).
    """
    used_g: set[int] = set()
    used_p: set[int] = set()
    pairs: list[tuple[int, int]] = []
    if sim_fn is None:
        for i, g in enumerate(gold):
            kg = key_fn(g)
            for j, p in enumerate(pred):
                if j not in used_p and key_fn(p) == kg:
                    used_g.add(i)
                    used_p.add(j)
                    pairs.append((i, j))
                    break
    else:
        cands = []
        for i, g in enumerate(gold):
            kg = key_fn(g)
            for j, p in enumerate(pred):
                kp = key_fn(p)
                if kg is not None and kp is not None and kg != kp:
                    continue
                s = sim_fn(g, p)
                if s and s > 0:
                    cands.append((-s, i, j))
        for _, i, j in sorted(cands):
            if i not in used_g and j not in used_p:
                used_g.add(i)
                used_p.add(j)
                pairs.append((i, j))
    pairs.sort()
    matched = [(gold[i], pred[j]) for i, j in pairs]
    return (matched, [g for i, g in enumerate(gold) if i not in used_g],
            [p for j, p in enumerate(pred) if j not in used_p])


def median(values: Sequence[float]) -> float | None:
    """Median of the non-None values, or None when there are none."""
    return percentile(values, 50)


def percentile(values: Sequence[float], p: float) -> float | None:
    """Linear-interpolated percentile (p in 0..100) of the non-None values, or None when there are none."""
    xs = sorted(v for v in values if v is not None)
    if not xs:
        return None
    if len(xs) == 1:
        return float(xs[0])
    k = (len(xs) - 1) * p / 100.0
    lo, hi = math.floor(k), math.ceil(k)
    return float(xs[lo] + (xs[hi] - xs[lo]) * (k - lo))
