"""Scorer for bid_leveling (#15), plan.md section 13, WP-A card.

Primary metric = mean of three numbers, exactly as the card defines:
1. exclusion recall: share of answer_key.exclusions found in the output. An output exclusion matches a key entry when
   it belongs to the same bidder (normalised name, rapidfuzz ratio >= 90) and its text (or `affects`) contains the key's
   `text_contains` (normalised, rapidfuzz partial_ratio >= 85). Matching is one-to-one. Only `exclusions` count
   (answer_key.not_mentioned_items has no text to match, per the Semantics section).
2. leveled totals within 2%: share of answer_key.leveled_totals bidders whose output leveled total is within 2%.
3. award: 1 when recommendation.bidder equals answer_key.award (same name matching), else 0.
Status rules (ANSWER_KEYS Semantics): a trap case scores 1 when the status is in expected_status, else 0. A non-trap
case expecting `ok` scores 0 on any other status unless that status is listed in expected_status.
`passed` = primary >= 0.8 (target recall 0.9 minus the 0.1 gate margin).
"""
from __future__ import annotations

import re
from typing import Any

from rapidfuzz import fuzz

PASS_AT = 0.8


def norm(s: Any) -> str:
    """Lower-case, unify quotes and dashes, collapse whitespace."""
    t = str(s or "").lower().translate(str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"}))
    return re.sub(r"\s+", " ", t).strip()


def name_match(a: Any, b: Any) -> bool:
    """Same bidder name after normalisation (fuzzy ratio >= 90)."""
    na, nb = norm(a), norm(b)
    return bool(na) and bool(nb) and (na == nb or fuzz.ratio(na, nb) >= 90)


def text_match(contains: Any, text: Any) -> bool:
    """The key's distinctive substring appears in the output text (partial_ratio >= 85)."""
    c, t = norm(contains), norm(text)
    return bool(c) and bool(t) and fuzz.partial_ratio(c, t) >= 85


def prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    """Precision, recall, F1 from counts; all-zero counts (nothing to find, nothing predicted) score 1.0."""
    if tp == fp == fn == 0:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0}


def status_gate(case: dict, envelope: dict) -> dict | None:
    """Score for the status rules, or None when the content must be graded."""
    key = case.get("answer_key", {})
    exp = key.get("expected_status", "ok")
    exp = [exp] if isinstance(exp, str) else list(exp)
    status = envelope.get("status")
    if case.get("trap") or "ok" not in exp:
        ok = status in exp
        return {"primary": 1.0 if ok else 0.0, "metrics": {"status": status, "trap": bool(case.get("trap"))},
                "passed": ok, "notes": f"status {status}, expected one of {exp}"}
    if status != "ok":
        ok = status in exp
        return {"primary": 1.0 if ok else 0.0, "metrics": {"status": status}, "passed": ok,
                "notes": f"status {status} on a case expecting ok" + (" (explicitly accepted)" if ok else "")}
    return None


def exclusion_recall(key_items: list[dict], out_exclusions: list[dict]) -> tuple[float, int, int]:
    """(recall, matched, total) of key exclusions against output exclusions per bidder."""
    pool = []
    for ex in out_exclusions or []:
        for it in ex.get("items", []) or []:
            pool.append((ex.get("bidder"), f"{it.get('text', '')} {it.get('affects') or ''}"))
    used: set[int] = set()
    hit = 0
    for k in key_items:
        for i, (bidder, text) in enumerate(pool):
            if i not in used and name_match(bidder, k["bidder"]) and text_match(k["text_contains"], text):
                used.add(i)
                hit += 1
                break
    return (hit / len(key_items) if key_items else 1.0), hit, len(key_items)


def _totals(rows: list[dict] | None) -> dict[str, float | None]:
    return {r.get("bidder"): r.get("total") for r in rows or []}


def levelled_share(key_totals: dict[str, float], out_rows: list[dict]) -> float:
    """Share of key bidders whose output leveled total is within 2%."""
    out = _totals(out_rows)
    if not key_totals:
        return 1.0
    ok = 0
    for name, want in key_totals.items():
        got = next((v for n, v in out.items() if name_match(n, name)), None)
        if got is not None and want and abs(got - want) <= 0.02 * abs(want):
            ok += 1
    return ok / len(key_totals)


def score(case: dict, envelope: dict) -> dict:
    """Primary = mean(exclusion recall, leveled totals within 2%, award matches)."""
    gate = status_gate(case, envelope)
    if gate is not None:
        return gate
    key = case["answer_key"]
    res = envelope.get("result") or {}
    recall, hit, total = exclusion_recall(key.get("exclusions", []), res.get("exclusions", []))
    lv = levelled_share(key.get("leveled_totals", {}), res.get("leveled_totals", []))
    award = 1.0 if name_match((res.get("recommendation") or {}).get("bidder"), key.get("award")) else 0.0
    primary = (recall + lv + award) / 3
    base = levelled_share(key.get("base_totals", {}), res.get("base_totals", []))
    return {"primary": primary, "metrics": {"exclusion_recall": recall, "exclusions_found": hit,
                                            "exclusions_total": total, "leveled_within_2pct": lv, "award": award,
                                            "base_totals_within_2pct": base},
            "passed": primary >= PASS_AT,
            "notes": f"recall {hit}/{total}, leveled {lv:.2f}, award {award:.0f}"}
