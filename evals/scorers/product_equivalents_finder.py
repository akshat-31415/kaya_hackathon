"""Scorer for product_equivalents_finder (plan.md section 13, WP-E).

Primary metric: per-requirement status accuracy. Every (key alternative, req_id) pair in the answer key is one item;
it is correct when the envelope has an alternative with the same model (spelling-insensitive, `model_aliases`
accepted) whose per_requirement status for that req_id equals the key. A missing alternative or requirement counts as
wrong. Secondary metrics: verifiable rate (share of alternatives and per-requirement items whose cited evidence is
verified in the envelope; must be 100%), overall agreement, extra models (output models not in the key).
Status: a non-trap case that does not end `ok` scores 0 (needs_review is not correct); a trap case scores 1 when the
status is in answer_key.expected_status. Traps must also return no alternative that meets every requirement.
"""
from __future__ import annotations

import re


def _norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _alt_index(alts: list[dict]) -> dict[str, dict]:
    return {_norm(a.get("model")): a for a in alts}


def _find(key_alt: dict, index: dict[str, dict]) -> dict | None:
    for name in [key_alt.get("model")] + list(key_alt.get("model_aliases") or []):
        if _norm(name) in index:
            return index[_norm(name)]
    return None


def verifiable_rate(envelope: dict) -> tuple[float, int]:
    """(share of cited evidence ids that are verified, count of cited ids) over alternatives and checks."""
    ev = {e["id"]: e for e in envelope.get("evidence", [])}
    ids = []
    for a in ((envelope.get("result") or {}).get("alternatives")) or []:
        for c in a.get("per_requirement") or []:
            if c.get("evidence_id"):
                ids.append(c["evidence_id"])
    for f in envelope.get("findings", []):
        ids += f.get("evidence_ids", [])
    if not ids:
        return 1.0, 0
    ok = sum(1 for i in ids if ev.get(i, {}).get("verified") is True)
    return ok / len(ids), len(ids)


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
    out = ((envelope.get("result") or {}).get("alternatives")) or []
    index = _alt_index(out)
    total = correct = overall_ok = 0
    wrong, matched_models = [], set()
    for ka in key.get("alternatives", []):
        oa = _find(ka, index)
        if oa is not None:
            matched_models.add(_norm(oa.get("model")))
        got = {c.get("req_id"): c.get("status") for c in (oa or {}).get("per_requirement", [])}
        for rid, st in (ka.get("per_requirement") or {}).items():
            total += 1
            if oa is not None and got.get(rid) == st:
                correct += 1
            else:
                wrong.append(f"{ka.get('model')}/{rid}: key {st} got {got.get(rid) if oa else 'missing alternative'}")
        if ka.get("overall") and oa is not None and oa.get("overall") == ka["overall"]:
            overall_ok += 1
    acc = correct / total if total else 1.0
    vr, n_ev = verifiable_rate(envelope)
    primary = acc if status in expected else 0.0
    notes = []
    if status not in expected:
        notes.append(f"status {status} not in {expected}: primary set to 0")
    if wrong:
        notes.append(f"wrong {len(wrong)}: " + "; ".join(wrong[:10]))
    n_key = len(key.get("alternatives", []))
    return {"primary": round(primary, 4),
            "metrics": {"status_accuracy": round(acc, 4), "items": total, "verifiable_rate": round(vr, 4),
                        "cited_evidence": n_ev, "overall_agreement": round(overall_ok / n_key, 4) if n_key else 1.0,
                        "extra_models": len([m for m in index if m not in matched_models]), "status": status},
            "passed": primary >= 0.7 and vr == 1.0, "notes": " | ".join(notes)}
