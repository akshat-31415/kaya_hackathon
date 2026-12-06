"""Deterministic core of #26: blocking, scoring, hard conflicts and constrained clustering.

Hard rule: two records are never merged when both state a model number and the normalised numbers differ, or when
both state a quantity of the same physical dimension (power, voltage, current, ...) and none of the values agree.
Pure Python (rapidfuzz, kaya.lookups.units); no model calls here.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from kaya.lookups import units

RATING_DIMS = {"power", "apparent_power", "voltage", "current", "frequency", "volume"}
_BASE = {"power": "W", "apparent_power": "VA", "voltage": "V", "current": "A", "frequency": "Hz", "volume": "L"}
RATING_TOL = 0.015
AUTO_MERGE = 0.85
AMBIGUOUS_MIN = 0.50
_MODEL_KW = re.compile(r"\b(?:model|mdl|cat(?:alog(?:ue)?)?\.?\s*(?:no\.?|number|#)?|part\s*(?:no\.?|number|#)|type)"
                       r"\s*[:#]?\s*([A-Za-z0-9][A-Za-z0-9\-_/.]{2,})", re.IGNORECASE)
_STOP = {"the", "and", "for", "with", "of", "a", "an", "to", "in", "per", "each", "ea", "unit", "units", "item",
         "supply", "furnish", "provide", "model", "type", "rated", "rating", "nominal"}


def norm_model(m: str | None) -> str | None:
    """Model number reduced to upper-case letters and digits (None when empty)."""
    if not m:
        return None
    n = re.sub(r"[^A-Z0-9]", "", m.upper())
    return n or None


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP]


def norm_text(text: str) -> str:
    """Lower-case words without stop words, for fuzzy comparison."""
    return " ".join(_words(text))


@dataclass
class Rec:
    """A record prepared for comparison."""

    id: str
    system: str
    text: str
    description: str
    maker: str | None
    model: str | None
    tag: str | None
    qty_dims: dict[str, list[float]] = field(default_factory=dict)  # dimension -> values in base units
    ntext: str = ""


def _to_base(value: float, unit: str) -> tuple[str, float] | None:
    dim = units.dimension(unit)
    if dim not in RATING_DIMS:
        return None
    try:
        return dim, units.convert(value, unit, _BASE[dim])
    except ValueError:
        return None


_RAW_UNITS = ("tons", "ton", "tr", "psi", "psig", "gpm", "cfm", "scfm", "lpm", "btu/h", "btu/hr", "btuh", "mbh", "bar",
              "rpm", "kwh", "ah", "mpa", "kpa", "l/s", "m3/h", "kcmil", "awg")
_RAW_RE = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s*-?\s*(" + "|".join(
    re.escape(u) for u in sorted(_RAW_UNITS, key=len, reverse=True)) + r")(?![A-Za-z0-9])", re.IGNORECASE)


def raw_unit_key(unit: str) -> str:
    """Key for a unit the converter does not know: lower case, plural dropped (tons -> ton)."""
    u = re.sub(r"\s+", "", unit.lower())
    return "raw:" + (u[:-1] if u.endswith("s") and len(u) > 3 else u)


def normalized_rating(value: float | None, unit: str | None) -> tuple[str, float] | None:
    """(dimension, value in the dimension's base unit) for a rating, or None when not convertible."""
    if value is None or not unit:
        return None
    return _to_base(float(value), unit)


def prepare(record) -> Rec:  # noqa: ANN001 (ItemRecord)
    """Build the comparison form of an ItemRecord."""
    a = record.attributes
    text = f"{record.text} {a.description or ''}"
    dims: dict[str, list[float]] = {}
    for v, u, _, _ in units.parse_quantity(text):
        r = _to_base(v, u)
        if r:
            dims.setdefault(r[0], []).append(r[1])
    for m in _RAW_RE.finditer(text):
        v = float(m.group(1).replace(",", "") + ("." + m.group(2) if m.group(2) else ""))
        dims.setdefault(raw_unit_key(m.group(3)), []).append(v)
    r = normalized_rating(a.rating_value, a.rating_unit)
    if r:
        dims.setdefault(r[0], []).append(r[1])
    elif a.rating_value is not None and a.rating_unit:  # unit the converter does not know: compare as written
        dims.setdefault(raw_unit_key(a.rating_unit), []).append(float(a.rating_value))
    model = norm_model(a.model)
    if model is None:
        m = _MODEL_KW.search(record.text)
        if m and re.search(r"\d", m.group(1)):
            model = norm_model(m.group(1))
    maker = (a.manufacturer or "").strip().lower() or None
    return Rec(id=record.record_id, system=record.system, text=record.text, description=a.description or "",
               maker=maker, model=model, tag=(a.tag or "").strip().upper() or None, qty_dims=dims,
               ntext=norm_text(f"{record.text} {a.description or ''}"))


def _close(x: float, y: float) -> bool:
    return abs(x - y) <= RATING_TOL * max(abs(x), abs(y), 1e-9)


def rating_relation(a: Rec, b: Rec) -> str:
    """'equal' (some dimension agrees), 'conflict' (a shared dimension never agrees), or 'unknown'."""
    shared = set(a.qty_dims) & set(b.qty_dims)
    if not shared:
        return "unknown"
    agree = any(_close(x, y) for d in shared for x in a.qty_dims[d] for y in b.qty_dims[d])
    conflict = any(not any(_close(x, y) for x in a.qty_dims[d] for y in b.qty_dims[d]) for d in shared)
    if conflict:
        return "conflict"
    return "equal" if agree else "unknown"


def hard_conflict(a: Rec, b: Rec) -> str | None:
    """Reason the two records must never be merged, or None."""
    if a.model and b.model and a.model != b.model:
        return f"model numbers differ ({a.model} vs {b.model})"
    if rating_relation(a, b) == "conflict":
        return "ratings differ"
    return None


@dataclass
class Pair:
    """Score of one record pair."""

    a: str
    b: str
    score: float
    basis: str
    strong: bool  # identifier-backed (model or tag equal)


def score_pair(a: Rec, b: Rec) -> Pair | None:
    """Score a pair that has no hard conflict; None when it has one."""
    if hard_conflict(a, b):
        return None
    reasons = []
    rel = rating_relation(a, b)
    sim = max(fuzz.token_sort_ratio(a.ntext, b.ntext), 0.85 * fuzz.token_set_ratio(a.ntext, b.ntext)) / 100.0
    same_maker = bool(a.maker and b.maker and (a.maker == b.maker or fuzz.ratio(a.maker, b.maker) >= 90))
    strong = False
    score = sim
    if a.model and a.model == b.model:
        score, strong = max(score, 0.92), True
        reasons.append(f"same model number {a.model}")
    if a.tag and a.tag == b.tag:
        score, strong = max(score, 0.88), True
        reasons.append(f"same tag {a.tag}")
    if same_maker:
        score = min(1.0, score + 0.05)
        reasons.append("same manufacturer")
    if rel == "equal":
        score = min(1.0, score + 0.10)
        reasons.append("ratings agree")
    elif rel == "unknown" and not strong:
        score = max(0.0, score - 0.05)
    reasons.append(f"description similarity {sim:.2f}")
    return Pair(a.id, b.id, round(score, 3), "; ".join(reasons), strong)


def candidate_pairs(recs: list[Rec]) -> list[Pair]:
    """All non-conflicting pairs from different systems or the same system, scored (blocking keeps it cheap).

    Blocking: a pair is scored when the records share a model, a tag, a manufacturer, a dimension-rating, or at least
    one significant word.
    """
    out: list[Pair] = []
    for i, a in enumerate(recs):
        wa = set(a.ntext.split())
        for b in recs[i + 1:]:
            if not (a.model and a.model == b.model) and not (a.tag and a.tag == b.tag) and \
                    not (a.maker and a.maker == b.maker) and not (wa & set(b.ntext.split())):
                continue
            p = score_pair(a, b)
            if p is not None and p.score >= AMBIGUOUS_MIN * 0.8:
                out.append(p)
    return out


def classify(p: Pair) -> str:
    """'merge' (auto), 'ask' (needs adjudication) or 'apart'."""
    if p.strong and p.score >= AMBIGUOUS_MIN:
        return "merge"
    if p.score >= AUTO_MERGE and p.basis.find("ratings agree") >= 0 and p.basis.find("same manufacturer") >= 0:
        return "merge"
    if p.score >= AMBIGUOUS_MIN:
        return "ask"
    return "apart"


def cluster(recs: list[Rec], merges: list[Pair]) -> list[list[str]]:
    """Merge records along pairs (best first) unless a hard conflict exists between any members of the two groups."""
    by_id = {r.id: r for r in recs}
    group = {r.id: [r.id] for r in recs}
    for p in sorted(merges, key=lambda p: -p.score):
        ga, gb = group[p.a], group[p.b]
        if ga is gb:
            continue
        if any(hard_conflict(by_id[x], by_id[y]) for x in ga for y in gb):
            continue
        ga.extend(gb)
        for x in gb:
            group[x] = ga
    seen, out = set(), []
    for r in recs:
        g = group[r.id]
        if id(g) not in seen:
            seen.add(id(g))
            out.append(sorted(g, key=lambda x: [q.id for q in recs].index(x)))
    return out


def make_item_key(members: list, recs_by_id: dict[str, Rec]) -> str:
    """Most common item_key among the members' attributes, else slug(description)-slug(rating)-hash."""
    keys = [m.attributes.item_key for m in members if m.attributes.item_key]
    if keys:
        best = max(set(keys), key=lambda k: (keys.count(k), -keys.index(k)))
        return best
    first = members[0]
    words = _words(first.attributes.description or first.text)[:2] or ["item"]
    rating = ""
    if first.attributes.rating_value is not None:
        rating = f"{first.attributes.rating_value:g}{(first.attributes.rating_unit or '').lower()}"
    h = hashlib.sha1("|".join(sorted(m.record_id for m in members)).encode()).hexdigest()[:6]
    return "-".join(p for p in ["-".join(words), rating, h] if p)


def corroborated(a: Rec, b: Rec) -> bool:
    """True when the pair shares an identifier beyond wording: equal model, equal tag or an agreeing rating."""
    return bool((a.model and a.model == b.model) or (a.tag and a.tag == b.tag) or rating_relation(a, b) == "equal")
