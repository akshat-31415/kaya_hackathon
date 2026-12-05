"""Offline tests for #22 submittal_review_drafter: stamp rule, comment safety, hook with the FakeLLM, scorer."""
from __future__ import annotations

import pytest

from evals.scorers import submittal_review_drafter as scorer
from kaya.specialists.submittal_review_drafter import rules


def item(req_id="R1", status="deviates", mandatory=None, note=None, spec="480 V", sub="208 V", param="voltage"):
    return {"req_id": req_id, "status": status, "mandatory": mandatory, "note": note, "spec_value": spec,
            "submitted_value": sub, "parameter": param}


@pytest.mark.parametrize("items,wrong,expected", [
    ([item(status="complies")], False, "approved"),
    ([], False, "approved"),
    ([item(status="complies"), item(status="not_applicable")], False, "approved"),
    ([item(mandatory=False)], False, "approved_as_noted"),
    ([item(mandatory=False), item("R2", "missing", False)], False, "approved_as_noted"),
    ([item(mandatory=False), item("R2", "deviates", True)], False, "revise_and_resubmit"),
    ([item("R1", "missing", True)], False, "revise_and_resubmit"),
    ([item(mandatory=None)], False, "revise_and_resubmit"),  # unknown counts as mandatory
    ([item(mandatory=None, note="Advisory item only")], False, "approved_as_noted"),
    ([item(mandatory=None, note="optional feature")], False, "approved_as_noted"),
    ([item(mandatory=True, note="optional")], False, "revise_and_resubmit"),  # explicit flag wins
    ([item(status="complies")], True, "rejected"),
    ([item(mandatory=False)], True, "rejected"),
])
def test_stamp_rule(items, wrong, expected):
    assert rules.stamp_for(items, wrong) == expected


def test_template_and_safety():
    d = item()
    t = rules.template_comment(d)
    assert "480 V" in t and "208 V" in t and rules.comment_is_safe(t, d)
    assert "not found" in rules.template_comment(item(status="missing", sub=None))
    assert not rules.comment_is_safe("Voltage must be 600 V.", d)  # 600 is not in the item
    assert rules.comment_is_safe("Provide 480 V equipment, not 208 V.", d)
    assert not rules.comment_is_safe("", d)


def _case(stamp, must):
    return {"answer_key": {"expected_status": "ok", "stamp": stamp, "must_comment_req_ids": must}}


def test_scorer():
    env = {"status": "ok", "result": {"stamp": "revise_and_resubmit", "comments": [
        {"req_id": "R1", "comment": "Voltage does not match."}, {"req_id": "R2", "comment": "x"}]}}
    s = scorer.score(_case("revise_and_resubmit", ["R1"]), env)
    assert s["primary"] == 1.0 and s["passed"]
    s = scorer.score(_case("revise_and_resubmit", ["R1", "R2"]), env)  # R2's comment is too short
    assert s["primary"] == 0.75 and not s["passed"]
    assert scorer.score(_case("approved", ["R1"]), env)["primary"] == 0.5
    assert scorer.score(_case("approved", []), {**env, "status": "needs_review"})["primary"] == 0.0
    trap = {"trap": True, "answer_key": {"expected_status": ["needs_review"]}}
    assert scorer.score(trap, {"status": "needs_review"})["primary"] == 1.0


def test_hook_with_fake_llm():
    from kaya.engine import llm
    from kaya.engine.fake import FakeLLM
    from kaya.engine.runner import run_specialist

    fake = FakeLLM()
    fake.add({"parsed": {"comments": [{"req_id": "R1", "comment": "Provide 480 V, not 208 V."},
                                      {"req_id": "R2", "comment": "Use 999 kW."}]}},
             specialist="submittal_review_drafter", phase="final")
    llm.set_fake(fake)
    try:
        comp = {"items": [
            {"req_id": "R1", "status": "deviates", "spec_value": "480 V", "submitted_value": "208 V",
             "parameter": "voltage", "mandatory": True},
            {"req_id": "R2", "status": "missing", "spec_value": "60 Hz", "parameter": "frequency", "mandatory": True},
            {"req_id": "R3", "status": "complies"}],
            "counts": {"complies": 1, "deviates": 1, "missing": 1, "not_applicable": 0}, "wrong_product": False}
        env = run_specialist("submittal_review_drafter", {"compliance": comp})
    finally:
        llm.set_fake(None)
    r = env.result
    assert r["stamp"] == "revise_and_resubmit"
    by = {c["req_id"]: c["comment"] for c in r["comments"]}
    assert by["R1"] == "Provide 480 V, not 208 V."          # safe model wording kept
    assert "999" not in by["R2"] and "60 Hz" in by["R2"]   # unsafe wording replaced by the template
    assert env.status == "ok" and all(e.verified for e in env.evidence)


def test_non_mandatory_missing_item_is_minor():
    assert rules.stamp_for([item("R1", "missing", False)], False) == "approved_as_noted"
    assert rules.stamp_for([item("R1", "missing", False), item("R2", "deviates", True)], False) == "revise_and_resubmit"
