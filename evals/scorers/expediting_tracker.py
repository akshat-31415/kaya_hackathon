"""Scorer for expediting_tracker (plan.md section 13, WP-F; Tier 1).

Primary metric: the share of PO lines in answer_key.final_promised whose final promised date is right. The final date
of a line is the `new` value of its last promised_date update in the output (updates are in received order), else the
date on the PO line in the input. Also reported: slips flagged on the right message (precision/recall of
(po, line, message_id) with a matching slip_days: the days the date moved at that message, or the total against the
first promise), and idempotence (re-feeding the same input leaves updates, slips and state_version unchanged; it
needs no model call because every message is already in the log). A non-trap case must end `ok`; a trap case
(expected_status without `ok`) scores 1 when its status is acceptable and no promised date was changed.
Kill-and-resume (answer_key.restart_after_message) is exercised by tests/specialists/test_expediting_tracker.py and
evals/dev/expediting_tracker/restart_check.py, not here.
"""
from __future__ import annotations

from datetime import date

from evals.metrics import prf


def _final_dates(case: dict, result: dict) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for po in case.get("input", {}).get("pos", []):
        for ln in po.get("lines", []):
            out[f"{po['po_number']}|{ln['line']}"] = ln.get("promised_date")
    for u in result.get("updates", []):
        if u.get("field") == "promised_date":
            out[f"{u['po_number']}|{u['line']}"] = u.get("new")
    return out


def _slip_ok(key_slip: dict, out_slips: list[dict], first: dict[str, str | None], result: dict) -> bool:
    for s in out_slips:
        if (s.get("po_number"), str(s.get("line")), s.get("message_id")) != \
                (key_slip["po_number"], str(key_slip["line"]), key_slip["flag_on_message_id"]):
            continue
        if s.get("slip_days") == key_slip["slip_days"]:
            return True
        # total against the first promise on that line, up to and including that message
        k = f"{s['po_number']}|{s['line']}"
        ups = [u for u in result.get("updates", []) if u.get("field") == "promised_date"
               and f"{u['po_number']}|{u['line']}" == k]
        total = 0
        for u in ups:
            if u.get("old") and u.get("new"):
                total += (date.fromisoformat(u["new"]) - date.fromisoformat(u["old"])).days
            if u.get("message_id") == s.get("message_id"):
                break
        if total == key_slip["slip_days"]:
            return True
    return False


def _idempotent(case: dict, result: dict) -> bool | None:
    n_lines = sum(len(p.get("lines", [])) for p in case.get("input", {}).get("pos", []))
    if (result.get("state_version") or 0) < n_lines + len(case.get("input", {}).get("messages", [])):
        return None
    try:
        from kaya.engine.runner import run_specialist

        again = run_specialist("expediting_tracker", case["input"]).result or {}
    except Exception:
        return None
    pick = lambda r: (r.get("updates"), r.get("slips"), r.get("state_version"))  # noqa: E731
    return pick(again) == pick(result)


def score(case: dict, envelope: dict) -> dict:
    """Score one case: {primary, metrics, passed, notes}."""
    key = case.get("answer_key", {})
    expected = key.get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    status = envelope.get("status")
    result = envelope.get("result") or {}
    status_ok = status in expected
    notes = [] if status_ok else [f"status {status} not in {expected}"]
    final = _final_dates(case, result)
    if "ok" not in expected:
        changed = [u for u in result.get("updates", []) if u.get("field") == "promised_date"]
        primary = 1.0 if status_ok and not changed else 0.0
        if changed:
            notes.append(f"{len(changed)} promised-date change(s) in a trap case")
        return {"primary": primary, "metrics": {"status": status, "promised_updates": len(changed)},
                "passed": primary == 1.0, "notes": " | ".join(notes)}
    want = key.get("final_promised", {})
    wrong = {k: (final.get(k), v) for k, v in want.items() if final.get(k) != v}
    correct = (len(want) - len(wrong)) / len(want) if want else 1.0
    primary = correct if status_ok else 0.0
    first = {f"{po['po_number']}|{ln['line']}": ln.get("promised_date")
             for po in case.get("input", {}).get("pos", []) for ln in po.get("lines", [])}
    out_slips = result.get("slips", [])
    key_slips = key.get("slips", [])
    tp = sum(1 for k in key_slips if _slip_ok(k, out_slips, first, result))
    slips = prf(tp, max(0, len(out_slips) - tp), len(key_slips) - tp)
    idem = _idempotent(case, result) if status_ok else None
    if wrong:
        notes.append("wrong final dates (got, want): " + str({k: v for k, v in list(wrong.items())[:4]}))
    if slips["f1"] < 1:
        notes.append(f"slips P={slips['precision']:.2f} R={slips['recall']:.2f}")
    if idem is False:
        notes.append("re-feeding changed the result")
    return {"primary": round(primary, 4),
            "metrics": {"final_promised_correct": correct, "slip_precision": slips["precision"],
                        "slip_recall": slips["recall"], "slip_f1": slips["f1"], "idempotent": idem,
                        "status": status},
            "passed": bool(primary == 1.0 and slips["f1"] == 1.0 and idem is not False), "notes": " | ".join(notes)}
