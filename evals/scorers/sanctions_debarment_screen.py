"""Scorer for sanctions_debarment_screen (plan.md 13, WP-D): F1 over matches, per the answer key.

Items are (query, matched list entry). An output match is a true positive when its query is a key query and its
matched_name matches a key matched_name for that query (rapidfuzz token_set_ratio >= 85 on normalised text). Output
matches are first collapsed to one per (query, normalised matched_name), because the same entity appears in both list
files. Output matches for other queries, or with another name, are false positives; key matches not found are false
negatives. Queries in the key's `clear` list that appear in an output match count as false positives through the
same rule. Status: a non-trap case must end `ok` or in the key's expected_status; a trap case needs a status in
expected_status. A wrong status scores 0.
"""
from __future__ import annotations

import re

from rapidfuzz import fuzz


def _n(s: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (s or "").lower())).strip()


def _prf(tp: int, fp: int, fn: int) -> dict:
    if tp == fp == fn == 0:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0}


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = key.get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    if status not in expected:
        return {"primary": 0.0, "metrics": {"status": status}, "passed": False,
                "notes": f"status {status} not in {expected}"}
    key_matches = key.get("matches", [])
    out = (envelope.get("result") or {}).get("matches") or []
    seen: dict[tuple[str, str], dict] = {}
    for m in out:
        seen.setdefault((m.get("query", ""), _n(m.get("matched_name"))), m)
    unmatched_key = list(range(len(key_matches)))
    tp = fp = 0
    wrong = []
    for (q, _), m in seen.items():
        hit = next((i for i in unmatched_key if key_matches[i]["query"] == q
                    and fuzz.token_set_ratio(_n(key_matches[i]["matched_name"]), _n(m.get("matched_name"))) >= 85), None)
        if hit is None:
            fp += 1
            wrong.append(f"{q!r} -> {m.get('matched_name')!r}")
        else:
            unmatched_key.remove(hit)
            tp += 1
    fn = len(unmatched_key)
    res = _prf(tp, fp, fn)
    missed = [key_matches[i]["query"] for i in unmatched_key]
    notes = []
    if wrong:
        notes.append("false positives: " + "; ".join(wrong[:6]))
    if missed:
        notes.append("missed: " + "; ".join(missed[:6]))
    return {"primary": round(res["f1"], 4),
            "metrics": {**{k: round(v, 4) for k, v in res.items()}, "tp": tp, "fp": fp, "fn": fn, "status": status},
            "passed": res["f1"] >= 0.6, "notes": " | ".join(notes)}
