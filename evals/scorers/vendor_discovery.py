"""Scorer for vendor_discovery (plan.md 13, WP-D): verifiable rate and judged relevance of the top 5.

- Capability skip: a non-trap case that ends needs_review with a reason containing "web search unavailable" is
  scored as capability-skipped (metrics.skipped = true, primary None so the harness leaves it out of the mean), not as a failure.
- Verifiable: a returned vendor is verifiable when one of its evidence items is a fetched web snapshot (source_id
  starting `url_`), is `verified`, and the vendor name appears in that evidence quote or in the saved snapshot text.
  The rate must be 100%; a lower rate scores primary 0.
- Relevance: the LLM judge (evals/judge.py) scores the first five vendors against the key's rubric (0 to 1).
- Primary = judged relevance when the verifiable rate is 100%, else 0. passed = primary >= 0.7.
- Trap case (an impossible need): primary 1 when the status is in expected_status and every returned vendor (if any)
  is verifiable, else 0.
"""
from __future__ import annotations

import re
from typing import Callable

JudgeFn = Callable[..., object]


def _norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (s or "").lower())).strip()


def _snapshot_text(source_id: str) -> str:
    try:
        from kaya.engine import cache

        snap = cache.get(source_id, "web/pages")
        return (snap or {}).get("text", "")
    except Exception:  # cache or engine unavailable: fall back to quotes only
        return ""


def vendor_verifiable(vendor: dict, evidence: dict[str, dict], snapshot_fn: Callable[[str], str] = _snapshot_text) -> bool:
    """True when the vendor name occurs in a verified fetched-page evidence item cited by the vendor."""
    name = f" {_norm(vendor.get('name'))} "
    if len(name.strip()) < 3:
        return False
    for eid in vendor.get("evidence_ids") or []:
        ev = evidence.get(eid)
        if not ev or not str(ev.get("source_id", "")).startswith("url_") or not ev.get("verified"):
            continue
        if name in f" {_norm(ev.get('quote'))} " or name in f" {_norm(snapshot_fn(ev['source_id']))} ":
            return True
    return False


def score(case: dict, envelope: dict, judge_fn: JudgeFn | None = None,
          snapshot_fn: Callable[[str], str] = _snapshot_text) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = key.get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    reason = ((envelope.get("handoff") or {}).get("reason") or "").lower()
    trap = bool(case.get("trap"))
    vendors = (envelope.get("result") or {}).get("vendors") or []
    evidence = {e["id"]: e for e in envelope.get("evidence") or []}
    if not trap and status == "needs_review" and "web search unavailable" in reason:
        return {"primary": None, "metrics": {"skipped": True, "status": status}, "passed": None,
                "notes": "capability-skipped: web search unavailable"}
    ver = [vendor_verifiable(v, evidence, snapshot_fn) for v in vendors]
    rate = (sum(ver) / len(ver)) if ver else 1.0
    metrics = {"status": status, "vendors": len(vendors), "verifiable_rate": round(rate, 4)}
    if trap:
        ok = status in expected and rate == 1.0
        return {"primary": 1.0 if ok else 0.0, "metrics": metrics, "passed": ok,
                "notes": f"trap: status {status}, expected {expected}, verifiable rate {rate:.2f}"}
    if status not in expected:
        return {"primary": 0.0, "metrics": metrics, "passed": False, "notes": f"status {status} not in {expected}"}
    if not vendors:
        return {"primary": 0.0, "metrics": {**metrics, "relevance": 0.0}, "passed": False, "notes": "no vendors returned"}
    relevance = 0.0
    rationale = ""
    if rate == 1.0:
        if judge_fn is None:
            from evals.judge import judge as judge_fn  # type: ignore[assignment]
        top = [{"name": v.get("name"), "location": v.get("location"), "website": v.get("website"),
                "relevance_reason": v.get("relevance_reason")} for v in vendors[:5]]
        verdict = judge_fn(key.get("rubric", ""), {"category": key.get("category"), "region": key.get("region")}, top)
        relevance, rationale = float(verdict.score), verdict.rationale
    primary = relevance if rate == 1.0 else 0.0
    notes = rationale if rate == 1.0 else f"verifiable rate {rate:.2f} < 1.0: primary 0"
    return {"primary": round(primary, 4), "metrics": {**metrics, "relevance": round(relevance, 4)},
            "passed": primary >= 0.7, "notes": notes}
