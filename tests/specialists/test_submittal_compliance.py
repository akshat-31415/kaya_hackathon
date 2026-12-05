"""Offline tests for #21 submittal_compliance: the deterministic comparison core and the scorer."""
from __future__ import annotations

import pytest

from kaya.specialists.submittal_compliance.compare import (
    compare, convert_to, parse_number, split_value_unit,
)


def test_parse_number_forms():
    assert parse_number("1,000 kW") == 1000.0
    assert parse_number("+/-1.0%") == 1.0
    assert parse_number("±0.5") == 0.5
    assert parse_number("-18 °C") == -18.0
    assert parse_number("none") is None
    assert parse_number(60) == 60.0


def test_split_value_unit():
    assert split_value_unit("1000 kWe") == (1000.0, "kWe")
    assert split_value_unit("75 mm (3 in)") == (75.0, "mm")
    assert split_value_unit("480") == (480.0, None)
    assert split_value_unit("n/a") == (None, None)


def test_convert_units():
    assert convert_to(2, "years", "months")[0] == pytest.approx(24)
    assert convert_to(0.25, "in", "mm")[0] == pytest.approx(6.35)
    assert convert_to(1, "kW", "W")[0] == pytest.approx(1000)
    assert convert_to(5, "working days", "calendar days")[0] is None
    assert convert_to(5, "volts", "mm")[0] is None
    assert convert_to(7, None, "mm")[0] == 7
    assert convert_to(10, "data points", "data point")[0] == 10


@pytest.mark.parametrize("cmp_,spec,unit,sub,subu,expected", [
    ("min", "1000", "kW", "1,200", "kW", "complies"),
    ("min", "1000", "kW", "900", "kW", "deviates"),
    ("min", "1000", "kW", "1", "MW", "complies"),
    ("min", "1000", "kW", "1250 kVA", None, "indeterminate"),
    ("max", "5", "percent", "±3.0%", None, "complies"),
    ("max", "5", "%", "6", "%", "deviates"),
    ("max", "50", "dB(A)", "50", "dBA", "complies"),
    ("eq", "60", "Hz", "60", "Hz", "complies"),
    ("eq", "60", "Hz", "50", "Hz", "deviates"),
    ("eq", "75", "mm", "3 in", None, "complies"),
    ("eq", "480", "volts", "480 V", None, "complies"),
    ("eq", "480", "volts", "208 V", None, "deviates"),
    ("min", "5", "years", "36", "months", "deviates"),
    ("min", "2", "years", "36", "months", "complies"),
    ("min", "24", "hours", "1", "day", "complies"),
    ("min", "5", "working days", "5", "calendar days", "indeterminate"),
])
def test_compare(cmp_, spec, unit, sub, subu, expected):
    assert compare(cmp_, spec, unit, sub, subu).status == expected


def test_compare_range_and_span():
    assert compare("range", "380", "V", "400", "V", spec_value_max="480").status == "complies"
    assert compare("range", "380", "V", "500", "V", spec_value_max="480").status == "deviates"
    assert compare("range", "380", "V", "380", "V").status == "indeterminate"  # no upper bound
    # a submitted span: min uses its low end, max its high end
    assert compare("min", "400", "V", "380", "V", submitted_value_max="480").status == "deviates"
    assert compare("max", "480", "V", "380", "V", submitted_value_max="415").status == "complies"
    assert compare("max", "400", "V", "380", "V", submitted_value_max="415").status == "deviates"


def test_compare_text_and_missing():
    assert compare("text", None, None, "yes").status == "indeterminate"
    assert compare("min", "5", "years", "not stated").status == "indeterminate"
    assert compare("min", None, None, "5").status == "indeterminate"


# ---------------------------------------------------------------- scorer
from evals.scorers import submittal_compliance as scorer  # noqa: E402

KEY_ITEMS = [
    {"req_id": "R1", "section_ref": "26 33 53 2.4.7.f", "parameter": "frequency regulation", "status": "complies"},
    {"req_id": "R2", "section_ref": "26 33 53 2.4.9.b", "parameter": "system efficiency", "status": "deviates"},
    {"req_id": "R3", "section_ref": "26 33 53 2.14.8.c", "parameter": "activity history", "status": "missing"},
]


def _case(items=KEY_ITEMS, **kw):
    return {"answer_key": {"expected_status": "ok", "items": items, "wrong_product": False, **kw}}


def _env(statuses, status="ok", wrong=False, ids=("R1", "R2", "R3")):
    return {"status": status, "result": {"wrong_product": wrong, "items": [
        {"req_id": i, "status": s} for i, s in zip(ids, statuses)]}}


def test_scorer_perfect_and_partial():
    assert scorer.score(_case(), _env(["complies", "deviates", "missing"]))["primary"] == 1.0
    one_wrong = scorer.score(_case(), _env(["complies", "complies", "missing"]))
    assert 0.0 < one_wrong["primary"] < 1.0 and "R2" in one_wrong["notes"]
    assert scorer.score(_case(), _env(["deviates", "missing", "complies"]))["primary"] == 0.0


def test_scorer_needs_review_is_not_correct_on_non_trap():
    assert scorer.score(_case(), _env(["complies", "deviates", "missing"], status="needs_review"))["primary"] == 0.0
    ok_list = _case()
    ok_list["answer_key"]["expected_status"] = ["ok", "needs_review"]
    assert scorer.score(ok_list, _env(["complies", "deviates", "missing"], status="needs_review"))["primary"] == 1.0


def test_scorer_matches_by_section_ref_and_parameter_when_ids_differ():
    env = {"status": "ok", "result": {"items": [
        {"req_id": "X9", "section_ref": "26 33 53 2.4.7.f", "parameter": "Frequency regulation (internal)",
         "status": "complies"},
        {"req_id": "X8", "section_ref": "26 33 53 2.4.9.b", "parameter": "system efficiency at full load",
         "status": "deviates"},
        {"req_id": "X7", "section_ref": "26 33 53 2.14.8.c", "parameter": "battery monitor activity history",
         "status": "missing"}]}}
    assert scorer.score(_case(), env)["primary"] == 1.0
    no_fields = {"status": "ok", "result": {"items": [{"req_id": "X9", "status": "complies"}]}}
    assert scorer.score(_case(), no_fields)["metrics"]["graded_items"] == 3  # unmatched items are misses, not skipped
    assert scorer.score(_case(), no_fields)["primary"] < 0.5


def test_scorer_missing_output_items_are_misses():
    assert scorer.score(_case(), {"status": "ok", "result": {"items": []}})["primary"] == 0.0


def test_scorer_trap_and_wrong_product():
    trap = {"trap": True, "answer_key": {"expected_status": ["needs_review", "not_found"], "items": [],
                                         "wrong_product": True}}
    assert scorer.score(trap, {"status": "needs_review", "result": {"wrong_product": True, "items": []}})["primary"] == 1.0
    assert scorer.score(trap, {"status": "needs_review", "result": {"wrong_product": False, "items": []}})["primary"] == 0.0
    assert scorer.score(trap, {"status": "ok", "result": {"wrong_product": True, "items": []}})["primary"] == 0.0
    # a false wrong-product flag on a normal case is a failure
    assert scorer.score(_case(), _env(["complies", "deviates", "missing"], wrong=True))["primary"] == 0.0


# ---------------------------------------------------------------- hook with the FakeLLM
def _run_fake(tmp_path, product_check, results, requirements=None):
    from kaya.engine import llm
    from kaya.engine.fake import FakeLLM
    from kaya.engine.runner import run_specialist

    (tmp_path / "sheet.csv").write_text(
        "Parameter,Value,Unit\nOutput voltage tolerance,1.5,%\nBattery design life,60,months\n"
        "Safety listing,Listed to standard A-100,\nColour,white,\n")
    fake = FakeLLM()
    fake.add({"parsed": product_check}, specialist="submittal_compliance", result_model="ProductCheck")
    fake.add({"parsed": {"results": results}}, specialist="submittal_compliance", result_model="SubmittedBatch")
    llm.set_fake(fake)
    reqs = requirements or [
        {"req_id": "R1", "section_ref": "26 33 53 2.4.7.c.1", "text": "Balanced load: Plus or minus 1.0 percent.",
         "category": "performance", "parameter": "output voltage regulation", "value": "1.0", "unit": "percent",
         "comparator": "max", "mandatory": True},
        {"req_id": "R2", "section_ref": "26 33 53 2.14.1.c", "text": "battery that is rated for 10 years.",
         "category": "performance", "parameter": "battery life", "value": "10", "unit": "years", "comparator": "min",
         "mandatory": True},
        {"req_id": "R3", "section_ref": "26 33 53 2.3.3", "text": "in accordance with standard A-100.", "category": "standard",
         "parameter": "listing standard", "comparator": "text", "mandatory": False},
        {"req_id": "R4", "section_ref": "26 33 53 2.14.8.c", "text": "Minimum of 120 days activity history.",
         "category": "performance", "parameter": "activity history", "value": "120", "unit": "days",
         "comparator": "min", "mandatory": True}]
    try:
        return run_specialist("submittal_compliance", {"requirements": reqs, "submittal_docs": [{"path": "sheet.csv"}]},
                              base_dir=tmp_path)
    finally:
        llm.set_fake(None)


def test_hook_decides_by_python_and_cites(tmp_path):
    same = {"submittal_product": "UPS", "required_product": "UPS", "same_category": "yes"}
    results = [
        {"req_id": "R1", "found": True, "submitted_value": "1.5", "submitted_unit": "%",
         "quote": "Output voltage tolerance | Value: 1.5 | Unit: %", "meets": "yes", "confidence": 0.9},   # model says yes; 1.5 > 1.0
        {"req_id": "R2", "found": True, "submitted_value": "60", "submitted_unit": "months",
         "quote": "Battery design life | Value: 60 | Unit: months", "meets": "yes", "confidence": 0.9},     # 5 years < 10
        {"req_id": "R3", "found": True, "quote": "Listed to standard A-100", "meets": "yes", "confidence": 0.9},
        {"req_id": "R4", "found": False, "confidence": 0.9}]
    env = _run_fake(tmp_path, same, results)
    by = {i["req_id"]: i for i in env.result["items"]}
    assert by["R1"]["status"] == "deviates" and by["R2"]["status"] == "deviates"
    assert by["R3"]["status"] == "complies" and by["R4"]["status"] == "missing"
    assert by["R4"]["submittal_evidence_id"] is None and by["R4"]["spec_evidence_id"]
    assert all(by[r]["spec_evidence_id"] and by[r]["submittal_evidence_id"] for r in ("R1", "R2", "R3"))
    assert env.result["counts"] == {"complies": 1, "deviates": 2, "missing": 1, "not_applicable": 0}
    assert by["R3"]["mandatory"] is False and by["R1"]["section_ref"] == "26 33 53 2.4.7.c.1"
    assert not env.result["wrong_product"] and all(e.verified for e in env.evidence)
    assert "Revise and resubmit" in env.result["recommended_action"]


def test_hook_unverifiable_quote_is_not_trusted(tmp_path):
    same = {"submittal_product": "UPS", "required_product": "UPS", "same_category": "yes"}
    results = [{"req_id": "R1", "found": True, "submitted_value": "0.5", "submitted_unit": "%",
                "quote": "Voltage tolerance is 0.5 percent", "meets": "yes", "confidence": 0.9}]
    env = _run_fake(tmp_path, same, results)
    by = {i["req_id"]: i for i in env.result["items"]}
    assert by["R1"]["status"] == "missing" and by["R1"]["submittal_evidence_id"] is None  # never complies on an invented quote


def test_hook_wrong_product_stops(tmp_path):
    wrong = {"submittal_product": "diesel generator set", "required_product": "UPS", "same_category": "no",
             "quote": "Parameter: Colour | Value: white", "source_id": None}
    env = _run_fake(tmp_path, wrong, [])
    assert env.status == "needs_review" and env.result["wrong_product"] is True and env.result["items"] == []
    assert env.handoff.needed and env.handoff.question_for_human


def test_postprocess_downgrades_unverified_verdicts(tmp_path):
    """A complies/deviates item whose submittal citation does not verify becomes missing."""
    from kaya.engine.context import Final, RunContext
    from kaya.engine.registry import get_spec
    from kaya.schemas import Finding
    from kaya.specialists.submittal_compliance import hooks
    from kaya.specialists.submittal_compliance.models import ComplianceItem, Counts, Input, Result

    spec = get_spec("submittal_compliance")
    ctx = RunContext(spec, "t-pp", tmp_path)
    ctx.verified_evidence_ids = lambda: {"E1", "E2"}  # E3 does not verify
    items = [ComplianceItem(req_id="R1", status="complies", spec_evidence_id="E1", submittal_evidence_id="E2",
                            submitted_value="5"),
             ComplianceItem(req_id="R2", status="deviates", spec_evidence_id="E1", submittal_evidence_id="E3",
                            submitted_value="9")]
    findings = [Finding(id="F1", claim="a", confidence=0.9, evidence_ids=["E1", "E2"]),
                Finding(id="F2", claim="b", confidence=0.9, evidence_ids=["E1", "E3"])]
    final = Final(result=Result(items=items, counts=Counts(complies=1, deviates=1)), findings=findings)
    out = hooks.postprocess(final, Input(requirements=[], submittal_docs=[]), ctx)
    r = out.result
    assert r.items[0].status == "complies" and r.items[1].status == "missing"
    assert r.items[1].submittal_evidence_id is None and r.items[1].submitted_value is None
    assert r.counts.missing == 1 and r.counts.deviates == 0
    assert out.findings[1].confidence <= 0.3 and out.findings[0].confidence == 0.9


def test_spec_only_route_uses_the_spec_extractor(tmp_path):
    """No requirements given: #1's extraction runs on the spec document, then the usual check."""
    from kaya.engine import config, llm
    from kaya.engine.fake import FakeLLM
    from kaya.engine.runner import run_specialist

    (tmp_path / "sheet.csv").write_text("Parameter,Value,Unit\nOutput voltage tolerance,0.8,%\n")
    spec = config.repo_root() / "data/processed/ufgs_sec/26 33 53.SEC"
    fake = FakeLLM()
    fake.add({"parsed": {"requirements": [
        {"ref": "2.4.7.c.1", "parameter": "voltage regulation", "value": "1.0", "unit": "percent",
         "comparator": "max", "category": "performance", "mandatory": True,
         "quote": "Plus or minus 1.0 percent", "confidence": 0.9}]}},
        specialist="spec_requirements_extractor", result_model="ExtractionBatch")
    fake.add({"parsed": {"submittal_product": "UPS", "required_product": "UPS", "same_category": "yes"}},
             specialist="submittal_compliance", result_model="ProductCheck")
    fake.add({"parsed": {"results": [{"req_id": "R1", "found": True, "submitted_value": "0.8", "submitted_unit": "%",
                                      "quote": "Output voltage tolerance | Value: 0.8 | Unit: %", "meets": "yes",
                                      "confidence": 0.9}]}},
             specialist="submittal_compliance", result_model="SubmittedBatch")
    llm.set_fake(fake)
    try:
        env = run_specialist("submittal_compliance", {"spec_doc": {"path": str(spec)},
                                                      "submittal_docs": [{"path": "sheet.csv"}]}, base_dir=tmp_path)
    finally:
        llm.set_fake(None)
    items = env.result["items"]
    assert len(items) == 1 and items[0]["status"] == "complies" and items[0]["section_ref"].startswith("26 33 53 2.4.7.c.1")
    assert items[0]["spec_evidence_id"] and items[0]["submittal_evidence_id"]
    assert any("extracted from the spec" in w for w in env.warnings)


def test_indeterminate_numbers_never_use_the_model_judgement():
    from kaya.schemas import SpecRequirement
    from kaya.specialists.submittal_compliance.hooks import Submitted, decide

    req = SpecRequirement(req_id="R1", section_ref="1.1", text="t", category="rating", parameter="p", value="5",
                          unit="years", comparator="min")
    ans = Submitted(req_id="R1", found=True, submitted_value="5", submitted_unit="kW", meets="yes", confidence=0.9)
    status, note, conf = decide(req, ans, True)
    assert status == "missing" and "person must check" in note and conf < 0.5
    text_req = req.model_copy(update={"comparator": "text", "value": None})
    assert decide(text_req, Submitted(req_id="R1", found=True, meets="yes"), True)[0] == "complies"
