"""Scorer for invoice_three_way_match (plan.md section 13, WP-F; Tier 3, smoke).

Primary: 0.5 * F1 of the discrepancy kinds (as sets; both empty = 1) + 0.5 * (1 when `approve` equals the key).
A non-trap case must end `ok` (otherwise 0); a trap case (expected_status without `ok`) scores 1 when its status is
acceptable and approve is false.
"""
from __future__ import annotations

from evals.metrics import set_prf


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = key.get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    res = envelope.get("result") or {}
    status_ok = status in expected
    notes = [] if status_ok else [f"status {status} not in {expected}"]
    if "ok" not in expected:
        primary = 1.0 if status_ok and not res.get("approve") else 0.0
        return {"primary": primary, "metrics": {"status": status}, "passed": primary == 1.0,
                "notes": " | ".join(notes)}
    got = {d.get("kind") for d in res.get("discrepancies", [])}
    want = set(key.get("discrepancy_kinds", []))
    m = set_prf(want, got)
    approve_ok = bool(res.get("approve")) == bool(key.get("approve"))
    primary = (0.5 * m["f1"] + 0.5 * (1.0 if approve_ok else 0.0)) if status_ok else 0.0
    if want != got:
        notes.append(f"kinds: missing {sorted(want - got)} extra {sorted(got - want)}")
    if not approve_ok:
        notes.append("approve differs from key")
    return {"primary": round(primary, 4), "metrics": {"kinds_f1": m["f1"], "approve_correct": approve_ok,
                                                      "status": status},
            "passed": bool(primary == 1.0), "notes": " | ".join(notes)}
