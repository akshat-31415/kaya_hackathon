"""Offline tests for #26 item_record_linker (FakeLLM, no network)."""
from __future__ import annotations

import json
import re

from evals.scorers.item_record_linker import score
from kaya.engine.runner import run_specialist
from kaya.specialists.item_record_linker import core
from kaya.specialists.item_record_linker.models import Input

SPEC = "item_record_linker"


def rec(rid, system, text, **attrs):
    attrs.setdefault("item_key", f"k-{rid}")
    attrs.setdefault("description", text)
    return {"system": system, "record_id": rid, "text": text, "attributes": attrs}


def _prep(**kw):
    return core.prepare(Input.model_validate({"records": [rec("X", "po", kw.pop("text", "pump"), **kw)]}).records[0])


def test_model_normalisation():
    assert core.norm_model("ab-12 3") == "AB123"
    assert core.norm_model(None) is None


def test_hard_rule_model_and_rating():
    a = _prep(text="Zed pump 10 hp", manufacturer="Zed", model="PX-100", rating_value=10, rating_unit="hp")
    b = _prep(text="Zed pump 10 hp", manufacturer="Zed", model="PX-200", rating_value=10, rating_unit="hp")
    c = _prep(text="Zed pump 15 hp", manufacturer="Zed", model="PX-100", rating_value=15, rating_unit="hp")
    assert core.hard_conflict(a, b) and core.score_pair(a, b) is None
    assert core.hard_conflict(a, c) == "ratings differ"


def test_units_are_normalised():
    a = _prep(text="transformer 2 MVA")
    b = _prep(text="transformer, 2000 kVA")
    c = _prep(text="transformer 1500 kVA")
    assert core.rating_relation(a, b) == "equal" and core.rating_relation(a, c) == "conflict"
    d = _prep(text="motor 75 hp")
    e = _prep(text="motor 55.9 kW")
    assert core.rating_relation(d, e) == "equal"


def test_model_in_text_counts_for_conflict():
    a = _prep(text="valve model VX-10", model="VX-10")
    b = _prep(text="valve, model VX-20")
    assert core.hard_conflict(a, b)


def test_cluster_never_chains_across_a_conflict():
    r = [_prep(text=f"pump {x}") for x in ("10 hp", "10 hp", "15 hp")]
    for i, x in enumerate(r):
        x.id = f"R{i}"
    merges = [core.Pair("R0", "R1", 0.9, "", True), core.Pair("R1", "R2", 0.95, "", True)]
    groups = core.cluster(r, merges)
    assert sorted(map(len, groups)) == [1, 2]


def _records():
    return [
        rec("A1", "spec", "Furnish pump rated 10 hp", rating_value=10, rating_unit="hp"),
        rec("A2", "po", "Zed Works pump model PX-100, 10 hp", manufacturer="Zed Works", model="PX-100",
            rating_value=10, rating_unit="hp"),
        rec("A3", "delivery", "Zed Works PX100 pump x2", manufacturer="Zed Works", model="PX100"),
        rec("B1", "po", "Zed Works pump model PX-100, 15 hp", manufacturer="Zed Works", model="PX-100",
            rating_value=15, rating_unit="hp"),
        rec("C1", "bid", "motor"), rec("C2", "po", "motor"),
    ]


def _fake_rulings(fake_llm, verdict="same"):
    def resp(messages):
        n = len(re.findall(r"Pair \d+:", json.dumps(messages)))
        return {"parsed": {"rulings": [{"pair": i, "verdict": verdict, "reason": "r"} for i in range(1, n + 1)]}}
    fake_llm.add({"parsed": None}, specialist=SPEC, result_model="PairRulings")
    fake_llm.rules[0]["response"] = resp


def test_links_and_never_merges_near_miss(state_dir, fake_llm):
    _fake_rulings(fake_llm, "same")
    env = run_specialist(SPEC, {"records": _records()})
    assert env.status == "ok", (env.handoff, env.warnings)
    cl = [sorted(c["member_ids"]) for c in env.result["clusters"]]
    assert ["A1", "A2", "A3"] in cl
    assert not any("B1" in c and "A2" in c for c in cl)
    assert all(e.verified for e in env.evidence)
    assert "B1" in env.result["unmatched"]


def test_generic_records_are_ambiguous_needs_review(state_dir, fake_llm):
    _fake_rulings(fake_llm, "unsure")
    recs = [r for r in _records() if r["record_id"].startswith("C")]
    env = run_specialist(SPEC, {"records": recs})
    assert env.status == "needs_review" and env.result["ambiguous"] and not env.result["clusters"]


def test_input_problems(state_dir):
    assert run_specialist(SPEC, {"records": _records()[:1]}).status == "needs_review"
    dup = [_records()[0], _records()[0]]
    assert run_specialist(SPEC, {"records": dup}).status == "needs_review"


def test_scorer():
    case = {"answer_key": {"expected_status": "ok", "clusters": [["a", "b"], ["c"]], "near_miss_pairs": [["a", "c"]]}}
    ok = {"status": "ok", "result": {"clusters": [{"member_ids": ["a", "b"]}]}}
    assert score(case, ok)["primary"] == 1.0
    bad = {"status": "ok", "result": {"clusters": [{"member_ids": ["a", "b", "c"]}]}}
    assert score(case, bad)["primary"] == 0.0 and not score(case, bad)["passed"]
    assert score(case, {"status": "needs_review", "result": {}})["primary"] == 0.0


def test_unconvertible_units_conflict():
    a = _prep(text="chiller 300 tons")
    b = _prep(text="chiller 500 tons")
    c = _prep(text="chiller, 300 ton")
    assert core.hard_conflict(a, b) == "ratings differ" and core.rating_relation(a, c) == "equal"
    d = _prep(text="vessel", rating_value=150, rating_unit="psi")
    e = _prep(text="vessel", rating_value=300, rating_unit="PSI")
    assert core.hard_conflict(d, e)
    f = _prep(text="pump 500 gpm")
    g = _prep(text="pump 750 gpm")
    assert core.hard_conflict(f, g)
