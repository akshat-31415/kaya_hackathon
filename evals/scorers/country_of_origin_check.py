"""Scorer for country_of_origin_check (plan.md section 13, WP-E; Tier 3).

Primary metric: 1 when the output origin equals the key origin (both null counts; countries compared after
normalisation, common spellings of the United States treated as equal), else 0, and the status is in
answer_key.expected_status (default ok for a non-null origin, not_found for null). Reported: whether a
domestic-content claim was returned, and the verifiable rate of the cited evidence.
"""
from __future__ import annotations

import re

_US = {"us", "usa", "unitedstates", "unitedstatesofamerica", "america"}


def _country(s: str | None) -> str | None:
    if s is None or not str(s).strip():
        return None
    n = re.sub(r"[^a-z]", "", str(s).lower())
    return "us" if n in _US else n


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    key_origin = key.get("origin")
    expected = key.get("expected_status", "ok" if key_origin else "not_found")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    result = envelope.get("result") or {}
    got = result.get("origin")
    origin_ok = _country(got) == _country(key_origin)
    status_ok = status in expected
    ev = {e["id"]: e for e in envelope.get("evidence", [])}
    cited = result.get("evidence_ids") or []
    verified = sum(1 for i in cited if ev.get(i, {}).get("verified") is True)
    primary = 1.0 if origin_ok and status_ok else 0.0
    notes = []
    if not origin_ok:
        notes.append(f"origin: key {key_origin!r} got {got!r}")
    if not status_ok:
        notes.append(f"status {status} not in {expected}")
    return {"primary": primary,
            "metrics": {"origin_correct": origin_ok, "status": status, "cited": len(cited),
                        "verified_cited": verified,
                        "domestic_claim_returned": bool(result.get("domestic_content_claim"))},
            "passed": bool(primary) and verified == len(cited), "notes": " | ".join(notes)}
