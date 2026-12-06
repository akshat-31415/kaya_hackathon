"""Offline tests for the #24 CPM core."""
import pytest

from kaya.specialists.schedule_delivery_risk import core

CSV = """activity_id,name,duration_days,predecessors,item_key
A,Start,10,,
B,Long path,30,A,
C,Short path,10,A,item-c
D,Gear install,5,B,item-d
E,Join (milestone),5,C;D,
F,Extra,3,C,item-f
"""


def acts():
    return core.parse_schedule(CSV)


def test_cpm_forward_backward_float():
    cpm = core.run_cpm(acts(), ["E"])
    assert cpm.es["E"] == 45 and cpm.ef["E"] == 50 and cpm.finish == 50
    assert cpm.tf["B"] == 0 and cpm.tf["D"] == 0
    assert cpm.tf["C"] == 25  # path A-C-E is 25 days shorter
    assert cpm.critical >= {"A", "B", "D", "E"}
    assert "C" not in cpm.critical


def test_milestone_impact_is_delay_minus_float_and_propagates():
    a = acts()
    base = core.run_cpm(a, ["E"])
    # 30 days late on a float-25 activity pushes E by 5
    assert core.milestone_impacts(a, base, ["E"], {"C": 30}) == {"E": 5}
    assert core.milestone_impacts(a, base, ["E"], {"C": 20}) == {"E": 0}
    assert core.milestone_impacts(a, base, ["E"], {"D": 7}) == {"E": 7}


def test_assess_ranks_by_impact_then_delay():
    a = acts()
    exp = {"item-d": core.to_date("2026-01-01", 40 + 4), "item-c": core.to_date("2026-01-01", 10 + 8),
           "item-f": core.to_date("2026-01-01", 10 + 40)}
    risks, joint, _ = core.assess(a, "2026-01-01", ["E"], exp)
    keys = [r.item_key for r in risks]
    assert keys == ["item-d", "item-f", "item-c"]  # F is no milestone path: impact 0, larger delay than C
    by = {r.item_key: r for r in risks}
    assert by["item-d"].impact_days == 4 and by["item-d"].critical
    assert by["item-c"].impact_days == 0 and by["item-c"].delay_days == 8 and not by["item-c"].critical


def test_on_time_items_are_not_listed():
    risks, joint, _ = core.assess(acts(), "2026-01-01", ["E"], {"item-c": "2026-01-11"})
    assert risks == [] and joint == {"E": 0}


def test_cycle_and_unknown_ids_are_errors():
    bad = CSV.replace("A,Start,10,,", "A,Start,10,E,")
    with pytest.raises(core.ScheduleError, match="cycle"):
        core.run_cpm(core.parse_schedule(bad), ["E"])
    with pytest.raises(core.ScheduleError, match="milestone"):
        core.run_cpm(acts(), ["ZZ"])
    with pytest.raises(core.ScheduleError, match="unknown predecessor"):
        core.run_cpm(core.parse_schedule(CSV.replace("C;D", "C;Q")), ["E"])


def test_dev_cases_match_independent_answer_keys():
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "evals" / "dev" / "schedule_delivery_risk"
    checked = 0
    for cj in sorted(root.glob("*/case.json")):
        case = json.loads(cj.read_text())
        key = case["answer_key"]
        text = (cj.parent / case["input"]["schedule"]["path"]).read_text()
        inp = case["input"]
        if key["expected_status"] != "ok":
            with pytest.raises(core.ScheduleError):
                core.run_cpm(core.parse_schedule(text), inp["milestones"])
            continue
        exp = core.expected_dates(inp["pos"], inp["updates"])
        risks, joint, _ = core.assess(core.parse_schedule(text), inp["project_start"], inp["milestones"],
                                      {k: v[0] for k, v in exp.items()})
        assert joint == key["milestone_impacts"]
        assert {r.item_key for r in risks if r.impact_days > 0} == set(key["critical_items"])
        assert {r.item_key for r in risks[:len(key["critical_items"])]} == set(key["critical_items"])
        checked += 1
    assert checked >= 4


def test_logic_on_dev_cases():
    import json
    from pathlib import Path
    from kaya.specialists.schedule_delivery_risk import logic
    root = Path(__file__).resolve().parents[2] / "evals" / "dev" / "schedule_delivery_risk"
    for cj in sorted(root.glob("*/case.json")):
        case = json.loads(cj.read_text())
        text = (cj.parent / "docs" / "schedule.csv").read_text()
        out = logic.analyse(case["input"], text)
        if case["answer_key"]["expected_status"] != "ok":
            assert out.status == "needs_review" and out.question
            continue
        assert out.status == "ok"
        top5 = [i["item_key"] for i in out.result["at_risk"][:5]]
        assert set(case["answer_key"]["critical_items"]) <= set(top5)
        got = {m["activity_id"]: m["impact_days"] for m in out.result["milestone_impacts"]}
        assert got == case["answer_key"]["milestone_impacts"]
