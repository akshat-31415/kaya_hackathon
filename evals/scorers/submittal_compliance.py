"""Scorer for submittal_compliance (#21). Primary metric (plan.md 13): macro-F1 over complies, deviates and missing,
per requirement.

Key items (answer_key.items) are matched to output items by req_id, else by section_ref + parameter (the section number
is ignored, the parameter must have rapidfuzz token_set_ratio >= 70). A key item with no output item counts as
predicted "none" (a miss). Key items whose status is not_applicable are not graded as gold, but an output of
complies/deviates/missing for them counts as a false positive for that label. Macro-F1 averages the F1 of the three
labels, a label absent from both key and output scoring 1.0.
A non-trap case whose status is not acceptable scores 0 (needs_review is never correct on a non-trap case unless the
key lists it). A case with answer_key.wrong_product true needs an acceptable status AND result.wrong_product true.
An output that flags wrong_product on a case whose key says false scores 0.
"""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from evals.metrics import macro_f1

LABELS = ["complies", "deviates", "missing"]
PARAM_MIN = 70


def _ref(s: str | None) -> str:
    t = re.sub(r"^\s*\d{2}\s\d{2}\s\d{2}(\.\d{2}\s\d{2})?\s*", "", str(s or ""))
    return re.sub(r"[\s()]+", "", t).strip(".").lower()


def _param(s: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (s or "").lower())).strip()


def match_item(key_item: dict, out_items: list[dict], used: set[int]) -> int | None:
    """Index of the output item for a key item (req_id first, then section_ref + parameter), or None."""
    rid = key_item.get("req_id")
    for j, o in enumerate(out_items):
        if j in used or rid is None or o.get("req_id") != rid:
            continue
        if o.get("section_ref") and key_item.get("section_ref") and _ref(o["section_ref"]) != _ref(key_item["section_ref"]):
            continue
        return j
    for j, o in enumerate(out_items):
        if j in used or not o.get("section_ref") or not key_item.get("section_ref"):
            continue
        if _ref(o["section_ref"]) == _ref(key_item["section_ref"]) and \
                fuzz.token_set_ratio(_param(o.get("parameter")), _param(key_item.get("parameter"))) >= PARAM_MIN:
            return j
    return None


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = key.get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    result = envelope.get("result") or {}
    flagged = bool(result.get("wrong_product"))
    is_trap = bool(case.get("trap")) or case.get("kind") == "trap" or "ok" not in expected
    if key.get("wrong_product") or is_trap:
        ok = status in expected and (flagged or not key.get("wrong_product"))
        return {"primary": 1.0 if ok else 0.0,
                "metrics": {"status": status, "trap_handled": ok, "wrong_product_flag": flagged},
                "passed": ok, "notes": f"trap: status {status}, expected {expected}, wrong_product flag {flagged}"}
    if status not in expected:
        return {"primary": 0.0, "metrics": {"status": status}, "passed": False,
                "notes": f"status {status} not in {expected}"}
    if flagged:
        return {"primary": 0.0, "metrics": {"status": status, "wrong_product_flag": True}, "passed": False,
                "notes": "flagged wrong_product on a case whose key says the product is right"}
    out_items = result.get("items") or []
    used: set[int] = set()
    gold, pred, notes = [], [], []
    cited = total = 0
    for k in key.get("items", []):
        j = match_item(k, out_items, used)
        got = None
        if j is not None:
            used.add(j)
            got = out_items[j].get("status")
            got = got if got in LABELS else "not_applicable"
        want = k.get("status")
        if want in LABELS:
            gold.append(want)
            pred.append(got)
            if got != want:
                notes.append(f"{k.get('req_id')} {k.get('parameter', '')[:40]}: key {want}, got {got}")
        elif got in LABELS:  # key says not applicable but a graded label was output: false positive
            gold.append("not_applicable")
            pred.append(got)
            notes.append(f"{k.get('req_id')}: key not_applicable, got {got}")
        if j is not None and want in ("complies", "deviates", "missing") and got == want:
            o = out_items[j]
            total += 1
            cited += int(bool(o.get("spec_evidence_id")) and (want == "missing" or bool(o.get("submittal_evidence_id"))))
    f1 = macro_f1(gold, pred, LABELS) if gold else 1.0
    accuracy = sum(1 for g, p in zip(gold, pred) if g == p) / len(gold) if gold else 1.0
    return {"primary": round(f1, 4),
            "metrics": {"macro_f1": round(f1, 4), "accuracy": round(accuracy, 4), "graded_items": len(gold),
                        "citation_complete": round(cited / total, 4) if total else None, "status": status},
            "passed": f1 >= 0.75, "notes": " | ".join(notes[:10])}
