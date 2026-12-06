"""Scorer for price_escalation_analyzer (#29). Primary metric (plan.md 13): justified amount within 1% of the key,
and traps caught.

Non-trap case: 1 when the status is acceptable (needs_review is never correct) and result.justified_amount is within
1% of answer_key.justified_amount (absolute difference below 0.50 when the key is 0), else 0. Trap case: 1 when the
status is one of expected_status (the justified_* keys are null), else 0. The verdict and series id are reported as
extra metrics.
"""
from __future__ import annotations

AMOUNT_TOL = 0.01
ZERO_TOL = 0.5


def _expected(key: dict) -> list[str]:
    e = key.get("expected_status", "ok")
    return [e] if isinstance(e, str) else list(e)


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = _expected(key)
    status = envelope.get("status")
    is_trap = bool(case.get("trap")) or "ok" not in expected
    if is_trap:
        ok = status in expected
        return {"primary": 1.0 if ok else 0.0, "metrics": {"status": status, "trap_handled": ok}, "passed": ok,
                "notes": f"trap: status {status}, expected {expected}"}
    if status not in expected:
        return {"primary": 0.0, "metrics": {"status": status}, "passed": False,
                "notes": f"status {status} not in {expected}"}
    result = envelope.get("result") or {}
    want, got = key.get("justified_amount"), result.get("justified_amount")
    if want is None or got is None:
        amount_ok = False
    elif abs(want) < 1e-9:
        amount_ok = abs(got) < ZERO_TOL
    else:
        amount_ok = abs(got - want) <= AMOUNT_TOL * abs(want)
    metrics = {"status": status, "amount_within_1pct": amount_ok,
               "verdict_match": result.get("verdict") == key.get("verdict"),
               "series_match": (result.get("clause_terms") or {}).get("series_id") == key.get("series_id")}
    note = "" if amount_ok else f"justified_amount {got} vs key {want}"
    return {"primary": 1.0 if amount_ok else 0.0, "metrics": metrics, "passed": amount_ok, "notes": note}
