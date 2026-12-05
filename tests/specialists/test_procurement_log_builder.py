"""Offline tests for the #4 date math."""
from kaya.specialists.procurement_log_builder import core


def test_order_by_subtracts_lead_review_shipping():
    # 10 weeks = 70 days, + 14 + 14 = 98 days before 2026-06-01
    assert core.order_by("2026-06-01", 10, 14, 14) == "2026-02-23"


def test_weeks_round_half_up():
    assert core.weeks_to_days(10.5) == 74 and core.weeks_to_days(0.1) == 1


def test_status_and_long_lead():
    e = core.build_entry("k", "2026-06-01", 10, 20, 14, 14, "2026-03-01")
    assert e["order_by_p50"] == "2026-02-23" and e["status"] == "late" and e["days_of_float_today"] == -6
    assert not e["long_lead"]
    e = core.build_entry("k", "2027-06-01", 40, 60, 14, 14, "2026-12-05")
    assert e["long_lead"] and e["status"] in {"on_track", "at_risk", "late"}


def test_status_at_risk_when_only_p90_passed():
    assert core.status_for("2026-04-01", "2026-02-01", "2026-03-01") == "at_risk"
    assert core.status_for("2026-04-01", "2026-03-15", "2026-03-01") == "on_track"


def _rows_csv():
    import csv
    from types import SimpleNamespace as NS
    from pathlib import Path
    out = []
    with open(Path(__file__).resolve().parents[2] / "data/processed/lead_time_reference.csv", encoding="utf-8") as fh:
        for i, d in enumerate(csv.DictReader(fh), start=1):
            f = lambda k: float(d[k]) if d[k] else None  # noqa: E731
            out.append(NS(row=i, category=d["category"], low_weeks=f("low_weeks"), mid_weeks=f("mid_weeks"),
                          high_weeks=f("high_weeks"), as_of=d["as_of"], kind=d["kind"], source_url=d["source_url"],
                          quote=d["quote"]))
    return out


def test_logic_matches_dev_keys():
    import json
    from pathlib import Path
    from kaya.specialists.procurement_log_builder import logic
    root = Path(__file__).resolve().parents[2] / "evals" / "dev" / "procurement_log_builder"
    rows = _rows_csv()
    for cj in sorted(root.glob("*/case.json")):
        case = json.loads(cj.read_text())
        inp = case["input"]
        text = (cj.parent / inp["schedule"]["path"]).read_text() if inp.get("schedule") else None
        out = logic.compute(inp, rows, text, inp["today"])
        key = case["answer_key"]
        if key["expected_status"] != "ok":
            assert out.status == "needs_review" and out.question
            continue
        assert out.status == "ok"
        got = {e["item_key"]: e for e in out.result["log"]}
        for k, want in key["log"].items():
            assert {f: got[k][f] for f in want} == want
