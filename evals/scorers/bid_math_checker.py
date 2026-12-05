"""Scorer for bid_math_checker (#17): primary = F1 of seeded errors (card).

An output error matches a key error when bidder (normalised name), line_no (leading zeros ignored; None and "" are the
same) and kind are all equal; matching is one-to-one. False positives count in precision. On cases with kind "real"
(a real bid tab with seeded edits) the real data contain genuine price outliers that the key does not list, so unlisted
`outlier` and `unbalanced` outputs are not counted as false positives there (plan 11.4 step 5: grade the seeded items);
arithmetic kinds (extension, sum, unit_mismatch) always count. Status rules as in evals/scorers/bid_leveling.py.
passed = F1 >= 0.6.
"""
from __future__ import annotations

from evals.scorers.bid_leveling import name_match, prf, status_gate

SOFT_KINDS = {"outlier", "unbalanced"}


def _line(v: object) -> str:
    s = str(v or "").strip().lstrip("0")
    return s.lower()


def score(case: dict, envelope: dict) -> dict:
    """F1 of key errors against the output errors."""
    gate = status_gate(case, envelope)
    if gate is not None:
        return gate
    key = case["answer_key"].get("errors", [])
    out = list((envelope.get("result") or {}).get("errors", []) or [])
    used: set[int] = set()
    tp = 0
    for k in key:
        for j, e in enumerate(out):
            if (j not in used and e.get("kind") == k["kind"] and _line(e.get("line_no")) == _line(k.get("line_no"))
                    and name_match(e.get("bidder"), k["bidder"])):
                used.add(j)
                tp += 1
                break
    unmatched = [e for j, e in enumerate(out) if j not in used]
    ignored = [e for e in unmatched if case.get("kind") == "real" and e.get("kind") in SOFT_KINDS]
    fp = len(unmatched) - len(ignored)
    m = prf(tp, fp, len(key) - tp)
    return {"primary": m["f1"], "metrics": {**m, "tp": tp, "fp": fp, "fn": len(key) - tp,
                                            "ignored_unlisted_soft": len(ignored)},
            "passed": m["f1"] >= 0.6, "notes": f"matched {tp}/{len(key)}, {fp} false positives"}
