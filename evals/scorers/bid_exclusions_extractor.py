"""Scorer for bid_exclusions_extractor (#16): primary = F1 of seeded items (card).

A key item is found when an output item's text (with `affects`) contains the key's `text_contains` (normalised,
partial_ratio >= 85); matching is one-to-one. Precision = matched output items / all output items, recall = matched
key items / all key items. The item `type` is reported as `type_accuracy` over matched items but does not change F1.
The bidder name is reported as `bidder_ok`. Status rules as in evals/scorers/bid_leveling.py. passed = F1 >= 0.6.
"""
from __future__ import annotations

from evals.scorers.bid_leveling import name_match, prf, status_gate, text_match


def score(case: dict, envelope: dict) -> dict:
    """F1 of key items against the output items."""
    gate = status_gate(case, envelope)
    if gate is not None:
        return gate
    key = case["answer_key"]
    res = envelope.get("result") or {}
    out = [f"{i.get('text', '')} {i.get('affects') or ''}" for i in res.get("items", []) or []]
    out_types = [i.get("type") for i in res.get("items", []) or []]
    used: set[int] = set()
    tp, type_ok = 0, 0
    for k in key.get("items", []):
        for j, text in enumerate(out):
            if j not in used and text_match(k["text_contains"], text):
                used.add(j)
                tp += 1
                type_ok += 1 if out_types[j] == k.get("type") else 0
                break
    m = prf(tp, len(out) - tp, len(key.get("items", [])) - tp)
    return {"primary": m["f1"], "metrics": {**m, "tp": tp, "type_accuracy": (type_ok / tp) if tp else None,
                                            "bidder_ok": name_match(res.get("bidder"), key.get("bidder"))},
            "passed": m["f1"] >= 0.6, "notes": f"matched {tp}/{len(key.get('items', []))} key items, {len(out)} output"}
