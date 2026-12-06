"""Scorer for supplier_risk_monitor (Tier 3 smoke, plan.md 13 and ANSWER_KEYS.md), WP-D.

Primary = 1 when (a) the status is in the key's expected_status, (b) no alert names a vendor in `no_alerts_for`,
and (c) every alert carries a URL and an evidence id. Otherwise 0. Alert quality for real vendors is not scored
automatically (the optional rubric is for the judge in P3).
"""
from __future__ import annotations

import re


def _n(s: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (s or "").lower())).strip()


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = key.get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    alerts = (envelope.get("result") or {}).get("alerts") or []
    banned = {_n(v) for v in key.get("no_alerts_for", [])}
    false_alerts = [a for a in alerts if _n(a.get("vendor")) in banned]
    unsupported = [a for a in alerts if not a.get("url") or not a.get("evidence_id")]
    status_ok = status in expected
    ok = status_ok and not false_alerts and not unsupported
    notes = []
    if not status_ok:
        notes.append(f"status {status} not in {expected}")
    if false_alerts:
        notes.append(f"{len(false_alerts)} alert(s) for vendors that must have none")
    if unsupported:
        notes.append(f"{len(unsupported)} alert(s) without url or evidence")
    return {"primary": 1.0 if ok else 0.0,
            "metrics": {"status": status, "alerts": len(alerts), "false_alerts": len(false_alerts),
                        "unsupported_alerts": len(unsupported)},
            "passed": ok, "notes": " | ".join(notes)}
