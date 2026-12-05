"""Confidence and status rules (plan.md section 8 item 7)."""
from __future__ import annotations

from kaya.schemas import Evidence, Finding

STRENGTH_VERIFIED_QUOTE = 1.0
STRENGTH_VERIFIED_URL = 0.6
STRENGTH_UNVERIFIED = 0.2


def evidence_strength(evs: list[Evidence]) -> float:
    """Best strength among a finding's evidence: 1.0 verified quote, 0.6 verified URL without quote, 0.2 otherwise."""
    best = 0.0
    for e in evs:
        if e.verified and e.quote.strip():
            best = max(best, STRENGTH_VERIFIED_QUOTE)
        elif e.verified and e.locator.url:
            best = max(best, STRENGTH_VERIFIED_URL)
        else:
            best = max(best, STRENGTH_UNVERIFIED)
    return best if evs else STRENGTH_UNVERIFIED


def apply_finding_confidence(findings: list[Finding], evidence: list[Evidence]) -> list[Finding]:
    """Finding confidence = min(model confidence, evidence strength), clamped to [0, 1]."""
    by_id = {e.id: e for e in evidence}
    out = []
    for f in findings:
        evs = [by_id[i] for i in f.evidence_ids if i in by_id]
        conf = max(0.0, min(1.0, f.confidence, evidence_strength(evs)))
        out.append(f.model_copy(update={"confidence": round(conf, 3)}))
    return out


def envelope_confidence(findings: list[Finding], main_ids: list[str] | None = None) -> float:
    """Default envelope confidence: mean confidence of the findings that carry the main answer (all by default)."""
    chosen = [f for f in findings if main_ids is None or f.id in main_ids]
    if not chosen:
        return 0.0
    return round(sum(f.confidence for f in chosen) / len(chosen), 3)


def decide_status(confidence: float, threshold: float, blocking: bool) -> str:
    """'ok' when confidence >= threshold and nothing blocks; otherwise 'needs_review'."""
    return "ok" if confidence >= threshold and not blocking else "needs_review"
