"""Scorer for spec_requirements_extractor (plan.md 13, WP-0 pilot).

Primary metric = recall of key requirements x value accuracy, exactly as the card defines it:
- A key requirement is recalled when the output has a requirement with the same paragraph ref (section_ref with the
  section number stripped) and a matching parameter (rapidfuzz token_set_ratio >= 50 on normalised names).
  Matching is one-to-one, best parameter similarity first; when several output requirements at the same ref match the
  parameter, an equal value breaks the tie (it never creates a match on its own).
- Value accuracy = share of recalled key requirements with a non-null key value whose output value equals it:
  numbers in the same unit within 1%; numbers in another unit of the same dimension within 3% after conversion
  (kaya.lookups.units), because specs print nominal dual units (e.g. 75 mm / 3 inches); different dimensions never
  match;
  text values compared after normalisation (one contained in the other).
- Status: a non-trap case that does not end `ok` scores 0 (needs_review is never correct on a non-trap case); a trap
  case scores 1 when the status is one of answer_key.expected_status, else 0.
"""
from __future__ import annotations

import re
from typing import Any

from rapidfuzz import fuzz

from evals.metrics import normalize_value
from kaya.lookups import units

PARAM_MIN = 50
REL_TOL = 0.01
REL_TOL_CONVERTED = 0.03


def _ref(section_ref: str | None) -> str:
    s = re.sub(r"^\s*(section\s+)?\d{2}\s\d{2}\s\d{2}(\.\d{2}\s\d{2})?\s*", "", str(section_ref or ""), flags=re.I)
    return re.sub(r"[\s()]+", "", s).strip(".").lower()


def _num(v: Any) -> float | None:
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:,\d{3})*(?:\.\d+)?|-?\.\d+", str(v or ""))
    return float(m.group(0).replace(",", "")) if m else None


def _is_numeric(v: Any) -> bool:
    return isinstance(v, (int, float)) or bool(re.fullmatch(r"\s*-?[\d,]*\.?\d+\s*", str(v or "")))


def value_matches(key_val: Any, key_unit: str | None, out_val: Any, out_unit: str | None) -> bool:
    """True when the output value equals the key value (unit-aware for numbers)."""
    if out_val is None or str(out_val).strip() == "":
        return False
    if _is_numeric(key_val):
        k, o = _num(key_val), _num(out_val)
        if k is None or o is None:
            return False
        ku, ou = units.normalize_unit(key_unit), units.normalize_unit(out_unit)
        tol = REL_TOL
        if ku and ou and ku != ou and units.same_dimension(ku, ou):
            try:
                o = units.convert(o, ou, ku)
            except ValueError:
                return False
            tol = REL_TOL_CONVERTED
        elif ku and ou and ku != ou:
            return False
        return abs(o - k) <= max(abs(k) * tol, 1e-9)
    a, b = normalize_value(key_val), normalize_value(out_val)
    return bool(a) and (a in b or b in a)


def _param_sim(a: str | None, b: str | None) -> float:
    return fuzz.token_set_ratio(normalize_value(a), normalize_value(b))


def match(key_reqs: list[dict], out_reqs: list[dict]) -> list[tuple[dict, dict]]:
    """One-to-one matches (key, output) by paragraph ref and parameter similarity (value equality breaks ties)."""
    cands = []
    for i, k in enumerate(key_reqs):
        for j, o in enumerate(out_reqs):
            if _ref(k.get("section_ref")) != _ref(o.get("section_ref")):
                continue
            sim = _param_sim(k.get("parameter"), o.get("parameter"))
            if sim < PARAM_MIN:
                continue
            tie = 1 if value_matches(k.get("value"), k.get("unit"), o.get("value"), o.get("unit")) else 0
            cands.append((tie, sim, i, j))
    cands.sort(key=lambda c: (-c[0], -c[1]))
    used_k, used_o, pairs = set(), set(), []
    for _, _, i, j in cands:
        if i in used_k or j in used_o:
            continue
        used_k.add(i)
        used_o.add(j)
        pairs.append((key_reqs[i], out_reqs[j]))
    return pairs


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = key.get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    is_trap = case.get("kind") == "trap" or "ok" not in expected
    if is_trap:
        ok = status in expected
        return {"primary": 1.0 if ok else 0.0, "metrics": {"status": status, "trap_handled": ok},
                "passed": ok, "notes": f"trap: status {status}, expected {expected}"}
    out_reqs = ((envelope.get("result") or {}).get("requirements")) or []
    key_reqs = key.get("requirements", [])
    pairs = match(key_reqs, out_reqs)
    recall = len(pairs) / len(key_reqs) if key_reqs else 1.0
    valued = [(k, o) for k, o in pairs if k.get("value") is not None]
    correct = sum(1 for k, o in valued if value_matches(k["value"], k.get("unit"), o.get("value"), o.get("unit")))
    value_acc = correct / len(valued) if valued else 1.0
    section_ok = (envelope.get("result") or {}).get("section_number") == key.get("section_number")
    primary = recall * value_acc
    notes = []
    if status not in expected:
        notes.append(f"status {status} not in {expected}: primary set to 0")
        primary = 0.0
    missed = [f"{k['section_ref']} {k['parameter']}" for k in key_reqs if all(k is not p[0] for p in pairs)]
    wrong = [f"{k['section_ref']} {k['parameter']}: key {k['value']} {k.get('unit') or ''} got {o.get('value')} "
             f"{o.get('unit') or ''}" for k, o in valued
             if not value_matches(k["value"], k.get("unit"), o.get("value"), o.get("unit"))]
    if missed:
        notes.append(f"missed {len(missed)}: " + "; ".join(missed[:8]))
    if wrong:
        notes.append(f"wrong values {len(wrong)}: " + "; ".join(wrong[:8]))
    return {"primary": round(primary, 4),
            "metrics": {"recall": round(recall, 4), "value_accuracy": round(value_acc, 4), "matched": len(pairs),
                        "key_requirements": len(key_reqs), "output_requirements": len(out_reqs),
                        "section_number_ok": section_ok, "status": status},
            "passed": primary >= 0.6, "notes": " | ".join(notes)}
