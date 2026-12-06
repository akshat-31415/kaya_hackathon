"""Scorer for submittal_register_builder (#2). Primary metric (plan.md 13): F1 over (section, sd_type, description).

A key item is matched by an output item with the same spec_section, the same sd_type and a description with
rapidfuzz ratio >= 85 on normalised text; matching is one-to-one, best similarity first. Precision = matched / output
items, recall = matched / key items. A non-trap case that does not end with an acceptable status scores 0 (needs_review
is never correct on a non-trap case unless the key lists it); a trap case scores 1 when the status is acceptable.
"""
from __future__ import annotations

import re

from rapidfuzz import fuzz

DESC_MIN = 85


def _norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (s or "").lower())).strip()


def _sec(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").upper().replace("SECTION", "")).strip()


def match_items(key_items: list[dict], out_items: list[dict]) -> list[tuple[dict, dict]]:
    """One-to-one (key, output) pairs with equal section and sd_type and description similarity >= DESC_MIN."""
    cands = []
    for i, k in enumerate(key_items):
        for j, o in enumerate(out_items):
            if _sec(k.get("spec_section")) != _sec(o.get("spec_section")) or k.get("sd_type") != o.get("sd_type"):
                continue
            sim = fuzz.ratio(_norm(k.get("description")), _norm(o.get("description")))
            if sim >= DESC_MIN:
                cands.append((sim, i, j))
    cands.sort(key=lambda c: -c[0])
    used_k: set[int] = set()
    used_o: set[int] = set()
    pairs = []
    for _, i, j in cands:
        if i in used_k or j in used_o:
            continue
        used_k.add(i)
        used_o.add(j)
        pairs.append((key_items[i], out_items[j]))
    return pairs


def f1(tp: int, n_out: int, n_key: int) -> dict:
    """Precision, recall and F1 (both 1.0 when key and output are both empty)."""
    if n_out == 0 and n_key == 0:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    p = tp / n_out if n_out else 0.0
    r = tp / n_key if n_key else 0.0
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0}


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = key.get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    is_trap = bool(case.get("trap")) or case.get("kind") == "trap" or "ok" not in expected
    if is_trap:
        ok = status in expected
        return {"primary": 1.0 if ok else 0.0, "metrics": {"status": status, "trap_handled": ok},
                "passed": ok, "notes": f"trap: status {status}, expected {expected}"}
    if status not in expected:
        return {"primary": 0.0, "metrics": {"status": status}, "passed": False,
                "notes": f"status {status} not in {expected}"}
    key_items = key.get("submittals", [])
    out_items = ((envelope.get("result") or {}).get("submittals")) or []
    pairs = match_items(key_items, out_items)
    m = f1(len(pairs), len(out_items), len(key_items))
    missed = [f"{k['spec_section']} {k['sd_type']} {k['description']}" for k in key_items
              if all(k is not p[0] for p in pairs)]
    extra = [f"{o.get('spec_section')} {o.get('sd_type')} {o.get('description')}" for o in out_items
             if all(o is not p[1] for p in pairs)]
    notes = []
    if missed:
        notes.append(f"missed {len(missed)}: " + "; ".join(missed[:6]))
    if extra:
        notes.append(f"extra {len(extra)}: " + "; ".join(extra[:6]))
    return {"primary": round(m["f1"], 4),
            "metrics": {**{k: round(v, 4) for k, v in m.items()}, "matched": len(pairs), "key_items": len(key_items),
                        "output_items": len(out_items), "status": status},
            "passed": m["f1"] >= 0.6, "notes": " | ".join(notes)}
