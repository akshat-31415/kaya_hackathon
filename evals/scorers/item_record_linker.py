"""Scorer for item_record_linker (plan.md section 13, WP-F; Tier 1).

Primary metric: pairwise F1 over record pairs. Gold pairs are all pairs inside an answer_key cluster; predicted pairs
are all pairs inside an output cluster (records in no cluster are singletons). Near-miss false merges (a pair listed
in answer_key.near_miss_pairs that ends in one output cluster) must be 0: any such merge sets primary to 0 and fails
the case. A non-trap case must end `ok`; a trap case (expected_status without `ok`) scores 1 only when its status is
acceptable and no near-miss pair is merged.
"""
from __future__ import annotations

from itertools import combinations

from evals.metrics import set_prf


def _pairs(clusters: list[list[str]]) -> set[frozenset[str]]:
    return {frozenset(p) for c in clusters for p in combinations(sorted(set(c)), 2)}


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = key.get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    result = envelope.get("result") or {}
    pred_clusters = [c.get("member_ids", []) for c in result.get("clusters", [])]
    pred = _pairs(pred_clusters)
    gold = _pairs(key.get("clusters", []))
    prf = set_prf(gold, pred)
    near = {frozenset(p) for p in key.get("near_miss_pairs", [])}
    false_merges = sorted(tuple(sorted(p)) for p in near & pred)
    status_ok = status in expected
    notes = []
    if not status_ok:
        notes.append(f"status {status} not in {expected}")
    if false_merges:
        notes.append(f"near-miss false merges: {false_merges}")
    if "ok" in expected:
        primary = prf["f1"] if status_ok and not false_merges else 0.0
        if status_ok:
            notes.append(f"P={prf['precision']:.2f} R={prf['recall']:.2f}")
    else:
        primary = 1.0 if status_ok and not false_merges else 0.0
    return {"primary": round(primary, 4),
            "metrics": {"pair_precision": prf["precision"], "pair_recall": prf["recall"], "pair_f1": prf["f1"],
                        "near_miss_false_merges": len(false_merges), "status": status},
            "passed": bool(primary == 1.0 or (primary > 0 and not false_merges and prf["f1"] >= 0.9)),
            "notes": " | ".join(notes)}
