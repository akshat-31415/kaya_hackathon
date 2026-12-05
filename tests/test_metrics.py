"""Unit tests for evals/metrics.py."""
from __future__ import annotations

import pytest

from evals import metrics as m


def test_prf_basic_and_empty():
    assert m.prf(0, 0, 0) == {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    r = m.prf(2, 1, 1)
    assert r["precision"] == pytest.approx(2 / 3) and r["recall"] == pytest.approx(2 / 3)
    assert m.prf(0, 3, 0)["f1"] == 0.0
    assert m.prf(0, 0, 2)["recall"] == 0.0


def test_set_prf():
    r = m.set_prf({"a", "b", "c"}, ["a", "b", "x"])
    assert r["tp"] == 2 and r["fp"] == 1 and r["fn"] == 1
    assert m.set_prf([], [])["f1"] == 1.0


def test_macro_f1():
    gold = ["complies", "deviates", "missing", "complies"]
    assert m.macro_f1(gold, gold) == 1.0
    pred = ["complies", "complies", "missing", "complies"]
    # complies f1 = 0.8, deviates 0, missing 1
    assert m.macro_f1(gold, pred) == pytest.approx((0.8 + 0 + 1) / 3)
    with pytest.raises(ValueError):
        m.macro_f1(["a"], [])


def test_within_pct_and_coverage():
    assert m.within_pct(101.9, 100, 2)
    assert not m.within_pct(103, 100, 2)
    assert not m.within_pct(None, 100, 2)
    assert m.within_pct(0, 0, 1)
    assert m.coverage([5, 20], [1, 1], [10, 10]) == 0.5
    assert m.coverage([], [], []) == 0.0


def test_normalize_and_values_equal():
    assert m.normalize_value("  Rated  “Voltage”. ") == 'rated "voltage"'
    assert m.values_equal("6.35", "6.350")
    assert m.values_equal("1,200", 1200)
    assert m.values_equal("480Y/277", "480y/277")
    assert not m.values_equal("6.35", "6.36")
    assert not m.values_equal(None, "1")


def test_fuzzy_match():
    assert m.fuzzy_match("Low voltage switchgear", "switchgear, low voltage")
    assert not m.fuzzy_match("transformer", "generator")
    assert not m.fuzzy_match("", "x")


def test_match_pairs_key_and_sim():
    gold = [{"k": "a"}, {"k": "b"}, {"k": "c"}]
    pred = [{"k": "b"}, {"k": "a"}, {"k": "z"}]
    matched, ug, up = m.match_pairs(gold, pred, key_fn=lambda x: x["k"])
    assert len(matched) == 2 and ug == [{"k": "c"}] and up == [{"k": "z"}]
    g2 = ["voltage rating", "main bus current"]
    p2 = ["main bus continuous current", "voltage"]
    matched, ug, up = m.match_pairs(g2, p2, key_fn=lambda x: None,
                                    sim_fn=lambda a, b: 1.0 if m.fuzzy_match(a, b, 70) else 0)
    assert ("voltage rating", "voltage") in matched and not ug and not up


def test_median_percentile():
    assert m.median([3, 1, 2]) == 2
    assert m.median([]) is None
    assert m.percentile([1, 2, 3, 4], 50) == 2.5
    assert m.percentile([10], 95) == 10
    assert m.percentile([1, None, 3], 100) == 3


def test_judge_clamps_and_handles_none(monkeypatch):
    llm = pytest.importorskip("kaya.engine.llm")
    from types import SimpleNamespace

    from evals import judge as j

    monkeypatch.setattr(llm, "complete", lambda *a, **k: SimpleNamespace(parsed=j._Verdict(score=1.7, rationale="ok")))
    assert j.judge("r", {"a": 1}, {"a": 1}).score == 1.0
    monkeypatch.setattr(llm, "complete", lambda *a, **k: SimpleNamespace(parsed=None))
    r = j.judge("r", {}, {})
    assert r.score == 0.0 and r.rationale == "judge returned no answer"
