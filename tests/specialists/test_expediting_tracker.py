"""Offline tests for #25 expediting_tracker (FakeLLM, no network): log, replay, idempotence, kill-and-resume."""
from __future__ import annotations

import json
import re

from evals.scorers.expediting_tracker import score
from kaya.engine.runner import run_specialist
from kaya.specialists.expediting_tracker import core, hooks

SPEC = "expediting_tracker"

POS = [{"po_number": "PO-100", "vendor": {"name": "Zed Works"}, "lines": [
    {"line": "1", "item_key": "k1", "description": "pump", "qty": 4, "unit_price": 10, "promised_date": "2027-03-01",
     "need_date": "2027-03-05"},
    {"line": "2", "item_key": "k2", "description": "valve", "qty": 2, "unit_price": 5, "promised_date": "2027-03-10",
     "need_date": "2027-03-12"}]}]


def msg(i, received, body, frm="sales@zed.example", subject="PO-100"):
    return {"message_id": f"m{i}", "received_at": received, "from_addr": frm, "subject": subject, "body": body}


M = [
    msg(1, "2027-01-12T09:00:00Z", "Line 1 is revised: new delivery date is March 14, 2027."),
    msg(2, "2027-01-13T09:00:00Z", "Line 2 will be delayed by 2 weeks."),
    msg(3, "2027-01-14T09:00:00Z", "FYI see below.\n> Line 1 is revised: new delivery date is March 14, 2027.",
        frm="buyer@proj.example"),
    msg(4, "2027-01-15T09:00:00Z", "Quantity on line 1 is reduced to 3 units."),
]
CHANGES = {
    "m1": [{"po_number": "PO-100", "line": "1", "field": "promised_date", "new_date": "2027-03-14",
            "quote": "new delivery date is March 14, 2027"}],
    "m2": [{"po_number": "PO-100", "line": "2", "field": "promised_date", "delay_amount": 2, "delay_unit": "weeks",
            "quote": "Line 2 will be delayed by 2 weeks."}],
    "m3": [],
    "m4": [{"po_number": "PO-100", "line": "1", "field": "qty", "new_qty": 3,
            "quote": "Quantity on line 1 is reduced to 3 units."}],
}


def install(fake_llm, changes=CHANGES):
    def resp(messages):
        text = json.dumps(messages)
        ids = re.findall(r'<message id=\\"(m\d+)\\"', text)
        return {"parsed": {"messages": [{"message_id": i, "changes": changes.get(i, [])} for i in ids]}}
    fake_llm.add({"parsed": None}, specialist=SPEC, result_model="Extraction")
    fake_llm.rules[0]["response"] = resp


def req(msgs, state="t1"):
    return {"state_id": state, "pos": POS, "messages": msgs}


def finals(env):
    out = {}
    for u in env.result["updates"]:
        if u["field"] == "promised_date":
            out[(u["po_number"], u["line"])] = u["new"]
    return out


def test_updates_slips_and_chase(state_dir, fake_llm):
    install(fake_llm)
    env = run_specialist(SPEC, req(M))
    assert env.status == "ok", (env.handoff, env.warnings)
    assert finals(env) == {("PO-100", "1"): "2027-03-14", ("PO-100", "2"): "2027-03-24"}
    slips = {(s["line"], s["message_id"]): (s["slip_days"], s["vs_need_date_days"]) for s in env.result["slips"]}
    assert slips == {("1", "m1"): (13, 9), ("2", "m2"): (14, 12)}
    assert any(u["field"] == "qty" and u["old"] == "4" and u["new"] == "3" for u in env.result["updates"])
    assert len(env.result["chase_emails"]) == 2 and env.result["chase_emails"][0]["to"] == "sales@zed.example"
    assert env.result["state_version"] == 2 + 4 and all(e.verified for e in env.evidence)
    assert not any(u["message_id"] == "m3" for u in env.result["updates"])  # a forward changes nothing


def test_refeed_is_idempotent_and_makes_no_model_call(state_dir, fake_llm):
    install(fake_llm)
    a = run_specialist(SPEC, req(M))
    n = len(fake_llm.calls)
    b = run_specialist(SPEC, req(M))
    assert len(fake_llm.calls) == n
    assert (a.result["updates"], a.result["slips"], a.result["state_version"]) == \
        (b.result["updates"], b.result["slips"], b.result["state_version"])
    case = {"input": req(M), "answer_key": {"expected_status": "ok", "slips": [
        {"po_number": "PO-100", "line": "1", "slip_days": 13, "flag_on_message_id": "m1"},
        {"po_number": "PO-100", "line": "2", "slip_days": 14, "flag_on_message_id": "m2"}],
        "final_promised": {"PO-100|1": "2027-03-14", "PO-100|2": "2027-03-24"}}}
    s = score(case, a.model_dump(mode="json"))
    assert s["primary"] == 1.0 and s["metrics"]["slip_f1"] == 1.0 and s["metrics"]["idempotent"] is True


def test_kill_and_resume_equals_one_shot(state_dir, fake_llm):
    install(fake_llm)
    one = run_specialist(SPEC, req(M, "oneshot"))
    run_specialist(SPEC, req(M[:2], "resumed"))  # process dies here; a new process starts with the full thread
    resumed = run_specialist(SPEC, req(M, "resumed"))
    assert finals(resumed) == finals(one)
    assert resumed.result["slips"] == one.result["slips"]
    assert resumed.result["state_version"] == one.result["state_version"]


def test_crash_during_write_then_resume(state_dir, fake_llm, monkeypatch):
    install(fake_llm)
    real = core.append_events
    calls = {"n": 0}

    def crashing(path, events):
        calls["n"] += 1
        if calls["n"] == 2:  # the message chunk: write half a line, then die
            with open(path, "ab") as f:
                f.write(b'{"type": "message", "message_id": "m1", "rec')
            raise RuntimeError("killed")
        real(path, events)

    monkeypatch.setattr(core, "append_events", crashing)
    assert run_specialist(SPEC, req(M, "crash")).status == "failed"
    monkeypatch.setattr(core, "append_events", real)
    env = run_specialist(SPEC, req(M, "crash"))
    assert env.status == "ok" and finals(env)[("PO-100", "2")] == "2027-03-24"
    assert env.result["state_version"] == 6


def test_late_message_is_replayed_in_received_order(state_dir, fake_llm):
    install(fake_llm)
    run_specialist(SPEC, req([M[1]], "late"))
    env = run_specialist(SPEC, req([M[0], M[1]], "late"))
    assert env.status == "ok"
    ordered = run_specialist(SPEC, req(M[:2], "ordered"))
    assert finals(env) == finals(ordered)


def test_bad_quote_and_unknown_po_are_dropped(state_dir, fake_llm):
    bad = {"m1": [{"po_number": "PO-100", "line": "1", "field": "promised_date", "new_date": "2027-03-14",
                   "quote": "text that is not in the message"}],
           "m2": [{"po_number": "PO-999", "line": "1", "field": "promised_date", "new_date": "2027-03-14",
                   "quote": "Line 2 will be delayed by 2 weeks."}],
           "m4": [{"po_number": "PO-100", "line": "1", "field": "promised_date", "new_date": "2027-05-01",
                   "quote": "Quantity on line 1 is reduced to 3 units."}]}
    install(fake_llm, bad)
    env = run_specialist(SPEC, req(M, "bad"))
    assert env.status == "needs_review" and not env.result["updates"] and len(env.warnings) >= 3


def test_nothing_to_apply_is_not_found(state_dir, fake_llm):
    install(fake_llm, {})
    env = run_specialist(SPEC, req(M, "none"))
    assert env.status == "not_found" and env.result["state_version"] == 6


def test_date_in_quote():
    assert core.date_in_quote("2027-03-14", "ship on 14 Mar 2027")
    assert core.date_in_quote("2027-03-14", "by March 14th")
    assert core.date_in_quote("2027-03-14", "3/14")
    assert not core.date_in_quote("2027-03-14", "by April 14")
    assert core.date_in_quote("2027-03-12", "this Friday")
    assert core.add_business_days(core.parse_date("2027-03-12"), 1).isoformat() == "2027-03-15"


def test_state_id_is_made_safe(state_dir):
    assert core.state_path("../../x").parent.name == "state" and ".." not in core.state_path("../../x").name


def test_hooks_models_import():
    assert hooks.CHUNK > 0


def test_stale_log_is_replaced_when_profile_or_pos_change(state_dir, fake_llm, monkeypatch):
    install(fake_llm)
    run_specialist(SPEC, req(M, "stale"))
    n = len(fake_llm.calls)
    run_specialist(SPEC, req(M, "stale"))
    assert len(fake_llm.calls) == n  # same profile, model and POs: the log is reused
    import copy
    pos2 = copy.deepcopy(POS)
    pos2[0]["lines"][0]["need_date"] = "2027-03-06"
    env = run_specialist(SPEC, {"state_id": "stale", "pos": pos2, "messages": M})
    assert len(fake_llm.calls) > n and any("fresh log" in w for w in env.warnings)
    monkeypatch.setenv("KAYA_FORCE_ROLE", "light")
    n = len(fake_llm.calls)
    run_specialist(SPEC, {"state_id": "stale", "pos": pos2, "messages": M})
    assert len(fake_llm.calls) > n  # another model: not reused


def test_quoted_text_does_not_name_lines():
    from kaya.specialists.expediting_tracker.core import strip_quoted
    assert "line 2" not in strip_quoted("Line 1 is late.\n> line 2 was fine\n-- Forwarded message --\nline 2")
