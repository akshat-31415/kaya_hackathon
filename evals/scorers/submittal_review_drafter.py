"""Scorer for submittal_review_drafter (#22). Primary metric (plan.md 13): stamp exact, plus every deviates or missing
item commented.

primary = 0.5 * (stamp equals the key) + 0.5 * (share of answer_key.must_comment_req_ids that have a non-empty
comment, 1.0 when the list is empty). `passed` needs both parts perfect. A non-trap case whose status is not in
expected_status scores 0 (needs_review is never correct on a non-trap case unless the key lists it); a trap case scores
1 when the status is acceptable.
"""
from __future__ import annotations

MIN_COMMENT_CHARS = 10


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
    result = envelope.get("result") or {}
    stamp_ok = result.get("stamp") == key.get("stamp")
    commented = {c.get("req_id") for c in result.get("comments") or []
                 if len((c.get("comment") or "").strip()) >= MIN_COMMENT_CHARS}
    must = list(key.get("must_comment_req_ids") or [])
    recall = (sum(1 for r in must if r in commented) / len(must)) if must else 1.0
    primary = 0.5 * float(stamp_ok) + 0.5 * recall
    notes = []
    if not stamp_ok:
        notes.append(f"stamp {result.get('stamp')} != key {key.get('stamp')}")
    lacking = [r for r in must if r not in commented]
    if lacking:
        notes.append("uncommented: " + ", ".join(lacking[:8]))
    return {"primary": round(primary, 4),
            "metrics": {"stamp_exact": stamp_ok, "comment_recall": round(recall, 4), "status": status},
            "passed": stamp_ok and recall == 1.0, "notes": " | ".join(notes)}
