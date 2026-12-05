"""Scorer for product_equivalents_finder (plan.md section 13, WP-E).

Primary metric: per-requirement status accuracy. Every (key alternative, req_id) pair in the answer key is one item;
it is correct when the envelope has an alternative with the same model (spelling-insensitive, `model_aliases`
accepted) whose per_requirement status for that req_id equals the key. A missing alternative or requirement counts as
wrong. Secondary metrics: verifiable rate (share of alternatives and per-requirement items whose cited evidence is
verified in the envelope; must be 100%), overall agreement, extra models (output models not in the key).
Status: a non-trap case that does not end `ok` scores 0 (needs_review is not correct); a trap case scores 1 when the
status is in answer_key.expected_status. Traps must also return no `equivalent` alternative and have a verifiable rate of 100%.
"""
from __future__ import annotations

import re


def _norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _src(a: dict) -> str:
    src = a.get("source") or {}
    return _norm(src.get("path") or src.get("url") or "")


def _alt_index(alts: list[dict]) -> dict[tuple[str, str], dict]:
    """Alternatives keyed by (source, model): the same model number on two sheets stays distinct."""
    return {(_src(a), _norm(a.get("model"))): a for a in alts}


def _find(key_alt: dict, index: dict[tuple[str, str], dict]) -> dict | None:
    ksrc = _norm(key_alt.get("source_path") or "")
    names = [_norm(n) for n in [key_alt.get("model")] + list(key_alt.get("model_aliases") or [])]
    for n in names:
        if ksrc and (ksrc, n) in index:
            return index[(ksrc, n)]
    for (src, model), alt in index.items():  # key without a source, or a source spelled differently
        if model in names and (not ksrc or ksrc.endswith(src) or src.endswith(ksrc)):
            return alt
    return None


def verifiable_rate(envelope: dict) -> tuple[float, int]:
    """(share of verifiable items, number of items). Items: every per-requirement evidence id, and every output
    alternative, which counts as verifiable only when a finding naming its model has a verified first evidence id
    (an alternative without such a finding is unverifiable)."""
    ev = {e["id"]: e for e in envelope.get("evidence", [])}

    def good(i: str | None) -> bool:
        return ev.get(i, {}).get("verified") is True

    pending: dict[str, list[dict]] = {}
    for f in envelope.get("findings", []):
        for ent in f.get("entities") or []:
            pending.setdefault(_norm(ent), []).append(f)
    items = []
    for a in ((envelope.get("result") or {}).get("alternatives")) or []:
        fs = pending.get(_norm(a.get("model"))) or []
        f = fs.pop(0) if fs else None  # same model on several sheets: findings are consumed in output order
        items.append(bool(f and f.get("evidence_ids") and good(f["evidence_ids"][0])))
        items += [good(c["evidence_id"]) for c in a.get("per_requirement") or [] if c.get("evidence_id")]
    return (sum(items) / len(items) if items else 1.0), len(items)


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = key.get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    is_trap = bool(case.get("trap")) or case.get("kind") == "trap" or "ok" not in expected
    if is_trap:
        alts = ((envelope.get("result") or {}).get("alternatives")) or []
        vr, _ = verifiable_rate(envelope)
        ok = status in expected and not any(a.get("overall") == "equivalent" for a in alts) and vr == 1.0
        return {"primary": 1.0 if ok else 0.0, "metrics": {"status": status, "trap_handled": ok,
                                                           "verifiable_rate": round(vr, 4)},
                "passed": ok, "notes": f"trap: status {status}, expected {expected}"}
    out = ((envelope.get("result") or {}).get("alternatives")) or []
    index = _alt_index(out)
    total = correct = overall_ok = 0
    wrong, matched = [], set()
    for ka in key.get("alternatives", []):
        oa = _find(ka, index)
        if oa is not None:
            matched.add((_src(oa), _norm(oa.get("model"))))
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
                        "extra_models": len([k for k in index if k not in matched]), "status": status},
            "passed": primary >= 0.7 and vr == 1.0, "notes": " | ".join(notes)}
