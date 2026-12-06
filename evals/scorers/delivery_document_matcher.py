"""Scorer for delivery_document_matcher (plan.md section 13, WP-F; Tier 3, smoke).

Primary: line accuracy. A key line {doc_line, po_number, po_line, status} is right when the output has a line with
the same doc_line label (compared after lower-casing and stripping non-alphanumerics), the same status and, unless
the status is unknown_item, the same po_number and po_line. Extra output lines (labels not in the key) count against
the score: primary = right / (key lines + extra output lines). A non-trap case must end `ok`; a trap case (expected
status without `ok`) scores 1 when its status is acceptable and it returned no lines.
"""
from __future__ import annotations

import re


def _k(s: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s if s is not None else "").lower())


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = key.get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    out = (envelope.get("result") or {}).get("lines", [])
    status_ok = status in expected
    notes = [] if status_ok else [f"status {status} not in {expected}"]
    if "ok" not in expected:
        primary = 1.0 if status_ok and not out else 0.0
        return {"primary": primary, "metrics": {"status": status, "lines": len(out)}, "passed": primary == 1.0,
                "notes": " | ".join(notes)}
    by_label = {_k(l.get("doc_line")): l for l in out}
    right, wrong = 0, []
    for k in key.get("lines", []):
        o = by_label.get(_k(k["doc_line"]))
        ok = o is not None and o.get("status") == k["status"]
        if ok and k["status"] != "unknown_item":
            ok = _k(o.get("po_number")) == _k(k.get("po_number")) and _k(o.get("po_line")) == _k(k.get("po_line"))
        if ok:
            right += 1
        else:
            wrong.append(f"{k['doc_line']}: want {k['status']} got {o.get('status') if o else None}")
    extra = len([l for l in out if _k(l.get("doc_line")) not in {_k(k["doc_line"]) for k in key.get("lines", [])}])
    denom = len(key.get("lines", [])) + extra
    primary = (right / denom if denom else 1.0) if status_ok else 0.0
    if wrong:
        notes.append("; ".join(wrong))
    return {"primary": round(primary, 4), "metrics": {"lines_right": right, "lines_key": len(key.get("lines", [])),
                                                      "extra_lines": extra, "status": status},
            "passed": bool(primary == 1.0), "notes": " | ".join(notes)}
