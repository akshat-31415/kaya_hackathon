"""Scorer for #24 schedule_delivery_risk. Primary: share of the seeded critical items (answer_key.critical_items)
found in the top 5 of `at_risk` (the target is 4 of 5). Also reports milestone impact days exact. A non-trap case that
does not end `ok` scores 0; a trap case scores 1 only with an acceptable status."""
from __future__ import annotations


def _allowed(key: dict) -> list[str]:
    exp = key.get("expected_status", "ok")
    return [exp] if isinstance(exp, str) else list(exp)


def score(case: dict, envelope: dict) -> dict:
    """Score one envelope against the case's answer key."""
    key = case["answer_key"]
    status = envelope.get("status")
    allowed = _allowed(key)
    if "ok" in allowed and status != "ok" and status in allowed:
        # honest-either-way case: content is graded only when the status is ok
        return {"primary": 1.0, "metrics": {"status_ok": True}, "passed": True,
                "notes": f"status {status} accepted, no content graded"}
    if "ok" not in allowed:
        hit = status in allowed
        return {"primary": 1.0 if hit else 0.0, "metrics": {"status_ok": hit}, "passed": hit,
                "notes": f"trap/expected {allowed}, got {status}"}
    res = envelope.get("result") or {}
    if status != "ok":
        return {"primary": 0.0, "metrics": {"milestone_exact": 0.0}, "passed": False, "notes": f"status {status}"}
    seeded = list(key.get("critical_items", []))
    ranked = sorted(res.get("at_risk", []), key=lambda r: r.get("rank", 10**9))
    top5 = [r.get("item_key") for r in ranked[:5]]
    found = [k for k in seeded if k in top5]
    denom = min(len(seeded), 5) or 1
    primary = min(len(found), denom) / denom
    exp = {k: int(v) for k, v in key.get("milestone_impacts", {}).items()}
    got = {m.get("activity_id"): m.get("impact_days") for m in res.get("milestone_impacts", [])}
    exact = sum(1 for k, v in exp.items() if got.get(k) is not None and int(round(got[k])) == v)
    mexact = exact / len(exp) if exp else 1.0
    return {"primary": primary, "metrics": {"critical_in_top5": len(found), "critical_seeded": len(seeded),
                                            "milestone_exact": mexact},
            "passed": primary >= 0.8, "notes": f"found {len(found)}/{len(seeded)} in top 5; milestone exact {mexact:.2f}"}
