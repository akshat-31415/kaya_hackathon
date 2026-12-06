"""Scorer for commercial_terms_reviewer (#18). Primary metric (plan.md 13): seeded risky-clause recall times risk-level
accuracy.

recall = share of answer_key.risky_clauses whose topic appears among the output clauses; risk accuracy = among those
found, the share whose risk level equals the key's (the highest risk among the output clauses of that topic is the one compared).
primary = recall x accuracy. A non-trap case whose status is not in expected_status scores 0. A trap case scores 1
when the status is acceptable. An empty key on a non-trap case scores 1 only when the output holds no high clause.
"""
from __future__ import annotations


ORDER = {"low": 0, "medium": 1, "high": 2}


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = key.get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    if bool(case.get("trap")) or "ok" not in expected:
        ok = status in expected
        return {"primary": 1.0 if ok else 0.0, "metrics": {"status": status, "trap_handled": ok}, "passed": ok,
                "notes": f"trap: status {status}, expected {expected}"}
    if status not in expected:
        return {"primary": 0.0, "metrics": {"status": status}, "passed": False,
                "notes": f"status {status} not in {expected}"}
    out = (envelope.get("result") or {}).get("clauses") or []
    gold = list(key.get("risky_clauses") or [])
    if not gold:
        ok = not any(c.get("risk") == "high" for c in out)
        return {"primary": 1.0 if ok else 0.0, "metrics": {"status": status}, "passed": ok, "notes": ""}
    found = right = 0
    notes = []
    for g in gold:
        same = [c for c in out if c.get("topic") == g["topic"]]
        if not same:
            notes.append(f"missed {g['topic']}")
            continue
        found += 1
        worst = max((c.get("risk") for c in same), key=lambda r: ORDER.get(r, -1))
        if worst == g["risk"]:
            right += 1
        else:
            notes.append(f"{g['topic']}: worst {worst} != {g['risk']}")
    low = list(key.get("low_topics") or [])
    low_ok = [t for t in low if all(c.get("risk") == "low" for c in out if c.get("topic") == t)
              and any(c.get("topic") == t for c in out)]
    recall = found / len(gold)
    acc = right / found if found else 0.0
    return {"primary": round(recall * acc, 4),
            "metrics": {"status": status, "recall": round(recall, 4), "risk_accuracy": round(acc, 4),
                        "low_topics_accuracy": round(len(low_ok) / len(low), 4) if low else None},
            "passed": recall == 1.0 and acc == 1.0, "notes": " | ".join(notes)}
