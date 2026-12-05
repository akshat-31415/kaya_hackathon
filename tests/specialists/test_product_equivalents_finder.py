"""Offline tests for #9 product_equivalents_finder (FakeLLM, no network)."""
from __future__ import annotations

import pytest

from kaya.engine.runner import run_specialist
from kaya.specialists.product_equivalents_finder.compare import compare, margin, parse_number
from kaya.specialists.product_equivalents_finder.hooks import overall
from kaya.specialists.product_equivalents_finder.models import RequirementCheck
from kaya.schemas import SpecRequirement

SHEET = """Acme Widgets data sheet for pumps
Model PX-100 delivers 50 L/min at 8 bar. Weight: 40 kg. Motor power: 2 kW.
Model PX-200 delivers 80 L/min at 8 bar. Weight: 90 lb. Motor power: 3 kW.
"""


def _req(i, parameter, comparator, value, unit, mandatory=True):
    return {"req_id": f"R{i}", "section_ref": f"1.{i}", "text": parameter, "category": "rating",
            "parameter": parameter, "value": value, "unit": unit, "comparator": comparator, "mandatory": mandatory}


def _case(tmp_path, reqs, category="pump"):
    f = tmp_path / "sheet.txt"
    f.write_text(SHEET)
    return {"specified": {"category": category}, "requirements": reqs, "candidates": [{"path": str(f)}],
            "k": 5, "use_web": False}


def _extraction(products, matches=True):
    values = [c for p in products for c in p.pop("checks")]
    return {"parsed": {"matches_category": matches, "product_type": "pump", "products": products,
                       "values": values}}


def _prod(model, checks, quote=None):
    for c in checks:
        c.setdefault("applies_to", [model])
    return {"manufacturer": "Acme Widgets", "model": model, "model_quote": quote or f"Model {model} delivers",
            "checks": checks}


def test_compare_units_and_comparators():
    assert compare("min", "10", "minutes", None, "12", "min") == "meets"
    assert compare("max", "1000", "kg", None, "2300", "lb") == "falls_short"
    assert compare("max", "1000", "kg", None, "2200", "lb") == "meets"
    assert compare("min", "1", "kW", None, "1.2", "kWe") == "meets"
    assert compare("max", "6", "in", None, "148", "mm") == "meets"
    assert compare("eq", "480", "V", None, "400", "V") == "falls_short"
    assert compare("range", "10", "A", "20", "15", None) == "meets"
    assert compare("min", "10", "kW", None, "5", "V") == "unknown"
    assert compare("min", "10", "kW", None, None, "kW") == "unknown"
    assert margin("100", "kW", "20", "kW") == pytest.approx(0.2)
    assert parse_number("1,250 kVA") == 1250.0


def test_overall_rules():
    reqs = [SpecRequirement(req_id="R1", section_ref="1", text="a", category="x", mandatory=True),
            SpecRequirement(req_id="R2", section_ref="1", text="b", category="x", mandatory=False)]
    ok = RequirementCheck(req_id="R1", status="meets")
    assert overall([ok, RequirementCheck(req_id="R2", status="meets")], reqs) == "equivalent"
    assert overall([ok, RequirementCheck(req_id="R2", status="unknown")], reqs) == "partial"
    assert overall([ok, RequirementCheck(req_id="R2", status="falls_short")], reqs) == "partial"
    assert overall([RequirementCheck(req_id="R1", status="falls_short"), ok], reqs) == "not_equivalent"


def test_python_decides_numbers_and_checks_quotes(tmp_path, state_dir, fake_llm):
    reqs = [_req(1, "flow", "min", "60", "L/min"), _req(2, "weight", "max", "50", "kg"),
            _req(3, "motor power", "min", "1", "kW")]
    p1 = _prod("PX-100", [
        # the model claims "meets" nowhere; Python compares: 50 < 60 falls short
        {"req_id": "R1", "found_value": "50", "found_unit": "L/min", "page": None, "quote": "delivers 50 L/min"},
        {"req_id": "R2", "found_value": "40", "found_unit": "kg", "quote": "Weight: 40 kg"},
        {"req_id": "R3", "found_value": "2", "found_unit": "kW", "quote": "this quote is not in the sheet"}])
    p2 = _prod("PX-200", [
        {"req_id": "R1", "found_value": "80", "found_unit": "L/min", "quote": "delivers 80 L/min"},
        {"req_id": "R2", "found_value": "90", "found_unit": "lb", "quote": "Weight: 90 lb"},
        {"req_id": "R3", "found_value": "3", "found_unit": "kW", "quote": "Motor power: 3 kW"}])
    invented = _prod("ZZ-999", [], quote="Model ZZ-999 delivers")
    fake_llm.add(_extraction([p1, p2, invented]), specialist="product_equivalents_finder", result_model="DocExtraction")
    env = run_specialist("product_equivalents_finder", _case(tmp_path, reqs))
    alts = {a["model"]: a for a in env.result["alternatives"]}
    assert set(alts) == {"PX-100", "PX-200"}  # the invented model is dropped
    st1 = {c["req_id"]: c["status"] for c in alts["PX-100"]["per_requirement"]}
    assert st1 == {"R1": "falls_short", "R2": "meets", "R3": "unknown"}  # unverifiable quote -> unknown
    st2 = {c["req_id"]: c["status"] for c in alts["PX-200"]["per_requirement"]}
    assert st2 == {"R1": "meets", "R2": "meets", "R3": "meets"}  # 90 lb = 40.8 kg
    assert alts["PX-200"]["overall"] == "equivalent" and alts["PX-100"]["overall"] == "not_equivalent"
    assert env.result["alternatives"][0]["model"] == "PX-200"  # best first
    assert env.status == "ok", (env.handoff, env.warnings)
    assert all(e.verified for e in env.evidence)
    assert env.usage.llm_calls == 1


def test_category_mismatch_is_not_found(tmp_path, state_dir, fake_llm):
    fake_llm.add(_extraction([], matches=False), specialist="product_equivalents_finder", result_model="DocExtraction")
    env = run_specialist("product_equivalents_finder", _case(tmp_path, [_req(1, "x", "min", "1", "kW")], "lasers"))
    assert env.status == "not_found" and env.result["alternatives"] == []


def test_impossible_rating_needs_review(tmp_path, state_dir, fake_llm):
    reqs = [_req(1, "motor power", "min", "500", "kW")]
    prods = [_prod("PX-100", [{"req_id": "R1", "found_value": "2", "found_unit": "kW",
                               "quote": "Motor power: 2 kW"}]),
             _prod("PX-200", [{"req_id": "R1", "found_value": "3", "found_unit": "kW",
                               "quote": "Motor power: 3 kW"}])]
    fake_llm.add(_extraction(prods), specialist="product_equivalents_finder", result_model="DocExtraction")
    env = run_specialist("product_equivalents_finder", _case(tmp_path, reqs))
    assert env.status == "needs_review" and env.handoff.question_for_human
    assert len(env.result["alternatives"]) == 2


def test_no_candidates_no_web_is_not_found(state_dir):
    env = run_specialist("product_equivalents_finder", {"specified": {"category": "pump"}, "candidates": None,
                                                        "requirements": [_req(1, "x", "min", "1", "kW")],
                                                        "use_web": False})
    assert env.status == "not_found" and env.usage.llm_calls == 0


def test_web_path_uses_fetched_text_only(tmp_path, state_dir, fake_llm, monkeypatch):
    from kaya.engine import ingest, webtools
    from kaya.specialists.product_equivalents_finder import hooks

    page = "Acme Widgets PX-300 pump. Motor power: 5 kW. Model PX-300 delivers 90 L/min."
    url = "https://example.invalid/px300.pdf"

    def fake_search(query, k=5, ctx=None):
        ctx.allowed_urls.add(url)
        return [{"title": "PX-300 data sheet", "url": url, "snippet": "", "engine": "fake"}]

    def fake_fetch(u, ctx=None):
        doc = ingest.text_document(page, webtools.url_source_id(u), u, u, kind="web")
        doc.meta.update({"url": u})
        for unit in doc.units:
            unit.locator["url"] = u
        ctx.add_document(doc)
        return doc

    monkeypatch.setattr(hooks.webtools, "web_search", fake_search)
    monkeypatch.setattr(hooks.webtools, "web_fetch", fake_fetch)
    prod = _prod("PX-300", [{"req_id": "R1", "found_value": "5", "found_unit": "kW", "quote": "Motor power: 5 kW"}],
                 quote="Model PX-300 delivers")
    ghost = _prod("PX-777", [], quote="Model PX-777 delivers")  # not in the fetched text: must be dropped
    fake_llm.add(_extraction([prod, ghost]), specialist="product_equivalents_finder", result_model="DocExtraction")
    inp = {"specified": {"category": "pump"}, "requirements": [_req(1, "motor power", "min", "2", "kW")],
           "candidates": None, "use_web": True}
    env = run_specialist("product_equivalents_finder", inp)
    assert [a["model"] for a in env.result["alternatives"]] == ["PX-300"]
    assert env.result["alternatives"][0]["source"]["url"] == url
    assert env.status == "ok", (env.handoff, env.warnings)
    assert all(e.verified for e in env.evidence)


def test_resolve_found_repairs_sloppy_model_output():
    from kaya.specialists.product_equivalents_finder.compare import resolve_found

    assert resolve_found("kW", "400 kW", "", "400 kW") == ("400", "kW")
    assert resolve_found("kg", "", "", "Shipping weight\n990 kg") == ("990", "kg")
    assert resolve_found("minutes", "", None, "Battery runtime\n8 min") == ("8", "min")
    assert resolve_found("kW", "750", None, "C750D6E\n750 (938)") == ("750", None)
    assert resolve_found("kW", "", None, "C750D6E\n750 (938)") == (None, None)  # ambiguous: no value
    assert resolve_found("kg", "40", None, "Weight: 40 lb") == ("40", "lb")


def test_duplicate_models_collapse_and_model_quote_names_the_model(tmp_path, state_dir, fake_llm):
    reqs = [_req(1, "motor power", "min", "1", "kW")]
    chk = [{"req_id": "R1", "found_value": "2", "found_unit": "kW", "quote": "Motor power: 2 kW"}]
    p = _prod("PX-100", [dict(c) for c in chk], quote="Weight: 40 kg")  # quote lacks the model number
    q = _prod("PX-100", [dict(c) for c in chk], quote="Weight: 40 kg")
    fake_llm.add(_extraction([p, q]), specialist="product_equivalents_finder", result_model="DocExtraction")
    env = run_specialist("product_equivalents_finder", _case(tmp_path, reqs))
    assert len(env.result["alternatives"]) == 1
    assert env.status == "ok" and not any("removed" in w for w in env.warnings), env.warnings


def test_impossible_single_candidate_and_unknown_ignored(tmp_path, state_dir, fake_llm):
    reqs = [_req(1, "motor power", "min", "500", "kW")]
    one = _prod("PX-100", [{"req_id": "R1", "found_value": "2", "found_unit": "kW", "quote": "Motor power: 2 kW"}])
    unk = _prod("PX-200", [])  # no value stated: unknown, must not disable the rule
    fake_llm.add(_extraction([one, unk]), specialist="product_equivalents_finder", result_model="DocExtraction")
    assert run_specialist("product_equivalents_finder", _case(tmp_path, reqs)).status == "needs_review"
    fake_llm.add(_extraction([_prod("PX-100", [{"req_id": "R1", "found_value": "2", "found_unit": "kW",
                                                 "quote": "Motor power: 2 kW"}])]),
                 specialist="product_equivalents_finder", result_model="DocExtraction")
    assert run_specialist("product_equivalents_finder", _case(tmp_path, reqs)).status == "needs_review"


def test_small_miss_stays_ok(tmp_path, state_dir, fake_llm):
    reqs = [_req(1, "motor power", "min", "4", "kW")]
    fake_llm.add(_extraction([_prod("PX-100", [{"req_id": "R1", "found_value": "2", "found_unit": "kW",
                                                 "quote": "Motor power: 2 kW"}])]),
                 specialist="product_equivalents_finder", result_model="DocExtraction")  # 2 vs 4 = exactly 2x
    assert run_specialist("product_equivalents_finder", _case(tmp_path, reqs)).status == "needs_review"
    reqs = [_req(1, "motor power", "min", "3", "kW")]  # 2 vs 3: small miss
    assert run_specialist("product_equivalents_finder", _case(tmp_path, reqs)).status == "ok"


def test_out_of_category_candidates_never_reach_the_web(tmp_path, state_dir, fake_llm, monkeypatch):
    from kaya.specialists.product_equivalents_finder import hooks

    def boom(*a, **k):
        raise AssertionError("web must not be used")

    monkeypatch.setattr(hooks.webtools, "web_search", boom)
    fake_llm.add(_extraction([], matches=False), specialist="product_equivalents_finder", result_model="DocExtraction")
    inp = _case(tmp_path, [_req(1, "x", "min", "1", "kW")], "lasers")
    inp["use_web"] = True
    env = run_specialist("product_equivalents_finder", inp)
    assert env.status == "not_found"
