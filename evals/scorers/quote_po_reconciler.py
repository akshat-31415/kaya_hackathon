"""Scorer for quote_po_reconciler (plan.md section 13, WP-F; Tier 2).

Primary metric: F1 of the seeded mismatches. A key mismatch {field, line_keys?} is found when the output has a
mismatch with the same field and, when the key gives line_keys, at least one output line key equal to one of them
(compared after lower-casing and stripping non-alphanumerics); each output mismatch matches at most one key item.
Output mismatches that match no key item are false positives. An empty key with an empty output scores 1. A non-trap
case must end `ok` (otherwise 0); a trap case (expected_status without `ok`) scores 1 when its status is acceptable
and no mismatch was reported.
"""
from __future__ import annotations

import re

from evals.metrics import prf


def _k(s: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = key.get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    out = (envelope.get("result") or {}).get("mismatches", [])
    status_ok = status in expected
    notes = [] if status_ok else [f"status {status} not in {expected}"]
    if "ok" not in expected:
        primary = 1.0 if status_ok and not out else 0.0
        return {"primary": primary, "metrics": {"status": status, "reported": len(out)}, "passed": primary == 1.0,
                "notes": " | ".join(notes)}
    used: set[int] = set()
    tp = 0
    missed = []
    for item in key.get("mismatches", []):
        want = {_k(x) for x in item.get("line_keys") or []}
        hit = None
        for i, m in enumerate(out):
            if i in used or m.get("field") != item["field"]:
                continue
            have = {_k(x) for x in m.get("line_keys") or []}
            if not want or want & have:
                hit = i
                break
        if hit is None:
            missed.append(f"{item['field']}{item.get('line_keys') or ''}")
        else:
            used.add(hit)
            tp += 1
    fp = len(out) - len(used)
    m = prf(tp, fp, len(key.get("mismatches", [])) - tp)
    if missed:
        notes.append("missed: " + ", ".join(missed))
    if fp:
        notes.append(f"{fp} unexpected mismatch(es): " + ", ".join(
            f"{o.get('field')}{o.get('line_keys')}" for i, o in enumerate(out) if i not in used))
    primary = m["f1"] if status_ok else 0.0
    return {"primary": round(primary, 4),
            "metrics": {"precision": m["precision"], "recall": m["recall"], "f1": m["f1"], "tp": tp, "fp": fp,
                        "status": status},
            "passed": bool(primary == 1.0), "notes": " | ".join(notes)}
