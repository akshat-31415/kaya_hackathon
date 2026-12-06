"""Scorer for #5 lead_time_predictor. Primary: coverage, 1 when the held-out source's published value lies inside
[P10, P90] (leave-one-source-out), else 0. Also reports the P50 error in weeks. A non-trap case that does not end
`ok` scores 0; a trap case scores 1 only when the status is one of the acceptable ones."""
from __future__ import annotations


def _statuses(key: dict) -> list[str]:
    exp = key.get("expected_status", "ok")
    return [exp] if isinstance(exp, str) else list(exp)


def score(case: dict, envelope: dict) -> dict:
    """Score one envelope against the case's answer key."""
    key = case["answer_key"]
    status = envelope.get("status")
    allowed = _statuses(key)
    if "ok" in allowed and status != "ok" and status in allowed:
        # honest-either-way case: content is graded only when the status is ok
        return {"primary": 0.0, "metrics": {"status_ok": True}, "passed": False,
                "notes": f"status {status} accepted, no content graded"}
    if "ok" not in allowed:
        hit = status in allowed
        return {"primary": 1.0 if hit else 0.0, "metrics": {"status_ok": hit}, "passed": hit,
                "notes": f"trap/expected {allowed}, got {status}"}
    res = envelope.get("result") or {}
    pub = key.get("published_value_weeks")
    lo, p50, hi = res.get("p10_weeks"), res.get("p50_weeks"), res.get("p90_weeks")
    if status != "ok" or pub is None or lo is None or hi is None:
        return {"primary": 0.0, "metrics": {"covered": False, "p50_error_weeks": None},
                "passed": False, "notes": f"status {status}, range missing"}
    covered = lo <= pub <= hi
    err = abs(p50 - pub) if p50 is not None else None
    return {"primary": 1.0 if covered else 0.0,
            "metrics": {"covered": covered, "p50_error_weeks": err, "category_match": res.get("category") is not None},
            "passed": covered, "notes": f"published {pub}, range [{lo}, {hi}], p50 {p50}"}
