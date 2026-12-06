"""Scorer for certification_check (plan.md section 13, WP-E; Tier 3).

Primary metric: share of the key's certifications whose output status equals the key status (matched by claim text,
spelling-insensitive). A claim missing from the output is wrong. Reported: false confirmations (output confirmed where
the key is not confirmed) and verifiable rate of the cited evidence. Status: a non-trap case that is not `ok` scores
0; a trap case scores 1 when the status is in answer_key.expected_status.
"""
from __future__ import annotations

import re


def _n(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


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
    out = {_n(c.get("cert")): c for c in ((envelope.get("result") or {}).get("certs")) or []}
    ev = {e["id"]: e for e in envelope.get("evidence", [])}
    certs = key.get("certs", {})
    correct, wrong, false_conf = 0, [], 0
    for cert, st in certs.items():
        got = out.get(_n(cert), {}).get("status")
        if got == st:
            correct += 1
        else:
            wrong.append(f"{cert}: key {st} got {got}")
        if got == "confirmed" and st != "confirmed":
            false_conf += 1
    cited = [c["evidence_id"] for c in out.values() if c.get("evidence_id")]
    verified = sum(1 for i in cited if ev.get(i, {}).get("verified") is True)
    acc = correct / len(certs) if certs else 1.0
    primary = acc if status in expected else 0.0
    notes = []
    if status not in expected:
        notes.append(f"status {status} not in {expected}: primary set to 0")
    if wrong:
        notes.append("wrong: " + "; ".join(wrong))
    return {"primary": round(primary, 4),
            "metrics": {"accuracy": round(acc, 4), "false_confirmations": false_conf, "cited": len(cited),
                        "verified_cited": verified, "status": status},
            "passed": primary >= 0.8 and false_conf == 0 and verified == len(cited), "notes": " | ".join(notes)}
