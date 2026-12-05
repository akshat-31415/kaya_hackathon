"""Scorer for #4 procurement_log_builder. Primary: exact date match, the share of (item, field) pairs with
field in {order_by_p50, order_by_p90} whose ISO date equals the key's, over every item in answer_key.log (items
missing from the output count as wrong). Also reports long_lead and status accuracy. A non-trap case that does not
end `ok` scores 0; a trap case scores 1 only with an acceptable status."""
from __future__ import annotations

DATE_FIELDS = ("order_by_p50", "order_by_p90")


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
    if status != "ok":
        return {"primary": 0.0, "metrics": {}, "passed": False, "notes": f"status {status}"}
    got = {r.get("item_key"): r for r in (envelope.get("result") or {}).get("log", [])}
    exp = key.get("log", {})
    date_hits = date_total = flag_hits = flag_total = 0
    for k, want in exp.items():
        row = got.get(k, {})
        for f in DATE_FIELDS:
            date_total += 1
            date_hits += int(row.get(f) == want.get(f))
        for f in ("long_lead", "status"):
            flag_total += 1
            flag_hits += int(row.get(f) == want.get(f))
    primary = date_hits / date_total if date_total else 0.0
    return {"primary": primary, "metrics": {"date_exact": primary, "flag_accuracy": flag_hits / flag_total if flag_total else 0.0,
                                            "items_found": sum(1 for k in exp if k in got), "items_expected": len(exp)},
            "passed": primary >= 0.8, "notes": f"{date_hits}/{date_total} dates exact"}
