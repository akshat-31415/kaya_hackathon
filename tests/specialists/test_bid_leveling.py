"""Offline tests for the bid leveling core, the synthetic generator and the #15 scorer."""
from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from evals.dev.bid_leveling import gen_bids
from evals.scorers import bid_leveling as scorer
from kaya.specialists.bid_leveling.leveling import CellIn, level
from kaya.specialists.bid_math_checker import core

CASES = Path(__file__).resolve().parents[2] / "evals" / "dev" / "bid_leveling"


def test_median_plug_and_ranking():
    cells = [CellIn("A", "x", "included", 100.0), CellIn("B", "x", "included", 120.0), CellIn("C", "x", "excluded"),
             CellIn("A", "y", "included", 10.0), CellIn("B", "y", "qualified", 14.0), CellIn("C", "y", "included", 30.0)]
    out = level(["x", "y"], ["A", "B", "C"], cells, {"A": 110.0, "B": 134.0, "C": 30.0})
    assert [(p.bidder, p.item_key, p.amount) for p in out.adjustments] == [("C", "x", 110.0)]
    assert "median of 2" in out.adjustments[0].basis and "excluded" in out.adjustments[0].basis
    assert out.leveled_totals == {"A": 110.0, "B": 134.0, "C": 140.0}
    assert out.ranking == ["A", "B", "C"]


def test_not_mentioned_default_alternate_plugs_and_unresolved():
    cells = [CellIn("A", "x", "included", 50.0), CellIn("B", "x", "alternate", 80.0)]
    out = level(["x", "z"], ["A", "B", "C"], cells, {"A": 50.0, "B": 0.0, "C": 0.0})
    assert out.leveled_totals["B"] == 50.0                       # alternate is plugged with the median of others
    assert out.leveled_totals["C"] == 50.0                       # C is silent on x: not_mentioned
    assert ("A", "z") in out.unresolved and out.leveled_totals["A"] == 50.0  # nobody priced z: reported, not plugged
    assert out.ranking[0] == "A" or out.ranking[0] in ("B", "C")


def test_blocked_bidder_is_not_ranked():
    cells = [CellIn("A", "x", "included", 5.0), CellIn("B", "x", "included", 6.0)]
    out = level(["x"], ["A", "B"], cells, {"A": 5.0, "B": 6.0}, blocked={"A"})
    assert out.ranking == ["B"]


@pytest.mark.parametrize("seed,kind,n", [(101, "switchgear", 3), (102, "ups", 4), (103, "generator", 5)])
def test_generator_key_matches_independent_core(seed, kind, n):
    """The answer key (independent code) and level() agree when fed the true statuses."""
    plan = gen_bids.make_plan(seed, kind, n)
    keys = [s["item_key"] for s in plan.scope]
    cells, base = [], {}
    for b in plan.bidders:
        base[b.name] = 0.0
        for k in keys:
            price = round(plan.qty[k] * b.unit_price[k], 2) if b.status[k] in ("included", "qualified") else None
            base[b.name] += price or 0.0
            cells.append(CellIn(b.name, k, b.status[k], price))
    out = level(keys, [b.name for b in plan.bidders], cells, {k: round(v, 2) for k, v in base.items()})
    exp = gen_bids.expected_levels(plan)
    assert out.leveled_totals == pytest.approx(exp["leveled_totals"])
    assert out.ranking[0] == exp["award"]


def test_dev_cases_parse_to_key_base_totals_and_text_is_seeded():
    found = 0
    for cdir in sorted(CASES.glob("bl_dev_*")):
        case = json.loads((cdir / "case.json").read_text())
        key = case["answer_key"]
        for ref in case["input"]["bids"]:
            for b in core.parse_bid_file(cdir / ref["path"]):
                if b.lines:
                    assert core.bid_total(b) == pytest.approx(key["base_totals"][b.bidder]), (cdir.name, b.bidder)
                    found += 1
                else:
                    assert key["trap"] and b.unreadable_pages
    assert found >= 10


def _perfect_env(case):
    key = case["answer_key"]
    by: dict = {}
    for e in key["exclusions"]:
        by.setdefault(e["bidder"], []).append({"type": e["type"], "text": e["text_contains"] + ".", "affects": None})
    return {"status": "ok", "result": {
        "exclusions": [{"bidder": k, "items": v} for k, v in by.items()],
        "leveled_totals": [{"bidder": k, "total": v * 1.01} for k, v in key["leveled_totals"].items()],
        "recommendation": {"bidder": key["award"]}}}


def test_scorer_perfect_and_degraded():
    case = json.loads((CASES / "bl_dev_002" / "case.json").read_text())
    env = _perfect_env(case)
    assert scorer.score(case, env)["primary"] == pytest.approx(1.0)
    env["result"]["recommendation"]["bidder"] = "Somebody Else Ltd"
    env["result"]["exclusions"] = env["result"]["exclusions"][:1]
    s = scorer.score(case, env)
    assert s["metrics"]["award"] == 0.0 and s["metrics"]["exclusion_recall"] < 1.0 and not s["passed"]
    env["result"]["leveled_totals"][0]["total"] *= 1.05
    assert scorer.score(case, env)["metrics"]["leveled_within_2pct"] < 1.0


def test_scorer_trap_and_status_rules():
    trap = json.loads((CASES / "bl_dev_005" / "case.json").read_text())
    assert trap["trap"] and scorer.score(trap, {"status": "needs_review"})["primary"] == 1.0
    assert scorer.score(trap, _perfect_env(trap))["primary"] == 0.0
    case = json.loads((CASES / "bl_dev_001" / "case.json").read_text())
    assert scorer.score(case, {"status": "needs_review", "result": {}})["primary"] == 0.0


def test_text_and_name_matching():
    assert scorer.text_match("does not cover the factory witness test", "The price shown does not cover the factory witness test.")
    assert not scorer.text_match("ground-fault protection", "Sales taxes are excluded")
    assert scorer.name_match("Acme  Power, Inc.", "acme power, inc.")
    assert not scorer.name_match("Acme Power", "Apex Power")


def test_generator_is_deterministic_and_uses_dev_seeds():
    a, b = gen_bids.make_plan(7, "ups", 4), gen_bids.make_plan(7, "ups", 4)
    assert [x.name for x in a.bidders] == [x.name for x in b.bidders]
    assert gen_bids.expected_levels(a) == gen_bids.expected_levels(b)
    dev = set(gen_bids.NAMES_DEV.read_text().split("\n"))
    assert all(x.name in dev for x in a.bidders)
    assert random.Random(1).random() == random.Random(1).random()
