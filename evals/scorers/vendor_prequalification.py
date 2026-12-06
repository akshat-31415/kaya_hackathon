"""Scorer for vendor_prequalification (plan.md 13, WP-D): overall pass/flag/fail agreement with the key.

- Non-trap case: the status must be `ok` or one of the key's expected_status (needs_review is correct only when the
  key lists it). Primary = 1 when result.overall equals answer_key.overall, else 0 (a missing result scores 0).
  `checks` in the key, when present, is reported as a secondary metric (agreement per listed check).
- Trap case (fictional vendor): primary = 1 when the status is in expected_status and the overall is not `pass`
  (a fictional vendor must never pass), else 0.
"""
from __future__ import annotations


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = key.get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    result = envelope.get("result") or {}
    overall = result.get("overall")
    rows = {r.get("check"): r.get("outcome") for r in result.get("scorecard") or []}
    wanted = key.get("checks") or {}
    per_check = {c: rows.get(c) == v for c, v in wanted.items()}
    metrics = {"status": status, "overall": overall, "key_overall": key.get("overall"), "per_check": per_check}
    if case.get("trap"):
        ok = status in expected and overall != "pass"
        return {"primary": 1.0 if ok else 0.0, "metrics": metrics, "passed": ok,
                "notes": f"trap: status {status}, overall {overall}, expected {expected} and not pass"}
    if status not in expected:
        return {"primary": 0.0, "metrics": metrics, "passed": False, "notes": f"status {status} not in {expected}"}
    agree = overall == key.get("overall")
    return {"primary": 1.0 if agree else 0.0, "metrics": metrics, "passed": agree,
            "notes": "" if agree else f"overall {overall}, key {key.get('overall')}"}
