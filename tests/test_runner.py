"""Runner, default tool loop, pilot specialist and eval harness, all with the FakeLLM."""
from __future__ import annotations

import json
import os
from types import SimpleNamespace

from conftest import LLM_FIXTURES, MINI_SPEC
from pydantic import BaseModel

from kaya.engine import loop, runstore
from kaya.engine.context import RunContext
from kaya.engine.fake import FakeLLM
from kaya.engine.runner import run_specialist


def test_pilot_on_mini_spec(state_dir):
    env = run_specialist("spec_requirements_extractor", {"spec_doc": {"path": str(MINI_SPEC)}})
    assert env.status == "ok", (env.handoff, env.warnings)
    reqs = env.result["requirements"]
    by_param = {r["parameter"]: r for r in reqs}
    assert by_param["rated voltage"]["value"] == "480"
    assert by_param["rated voltage"]["section_ref"] == "26 90 00 2.1.a"
    assert by_param["enclosure paint thickness"]["value"] is None  # value not in the paragraph: removed
    assert "unknown paragraph" not in by_param  # unknown ref dropped
    assert all(e.verified for e in env.evidence)
    assert all(r["evidence_id"] in {e.id for e in env.evidence} for r in reqs)
    assert env.usage.llm_calls == 1 and env.usage.provider == "fake"
    assert any("not found in the paragraph" in w for w in env.warnings)
    stored = runstore.get_run(env.run_id)
    assert stored and stored["envelope"]["status"] == "ok" and stored["steps"]


def test_pilot_trap_not_a_spec(tmp_path, state_dir):
    f = tmp_path / "letter.txt"
    f.write_text("Dear supplier, please quote 3 transformers by Friday.\nThanks.")
    env = run_specialist("spec_requirements_extractor", {"spec_doc": {"path": str(f)}})
    assert env.status == "needs_review"
    assert env.handoff.needed and env.handoff.question_for_human
    assert env.usage.llm_calls == 0


def test_bad_input_gives_failed_envelope(state_dir):
    env = run_specialist("spec_requirements_extractor", {"wrong": 1})
    assert env.status == "failed" and env.result is None and env.handoff.reason


def test_missing_document_gives_failed_envelope(state_dir):
    env = run_specialist("spec_requirements_extractor", {"spec_doc": {"path": "does/not/exist.pdf"}})
    assert env.status == "failed"


class LoopResult(BaseModel):
    answer: str
    evidence_id: str | None = None


def _loop_spec():
    return SimpleNamespace(id="loop_test", name="Loop test", Result=LoopResult, tools=["search_documents"],
                           max_turns=3, model_role="main", effort="medium", max_tokens=1000, timeout_s=60,
                           prompt_text=lambda: "You answer questions.", extra_tools=lambda: [])


def test_default_loop_tools_then_final(state_dir, fake_llm):
    from kaya.engine import llm
    from kaya.engine.ingest import ingest
    from kaya.engine import grounding

    sid = ingest(MINI_SPEC).source_id
    rules = json.loads((LLM_FIXTURES / "generic_loop.json").read_text().replace("@MINI", sid))["rules"]
    fake = FakeLLM(rules=rules)
    llm.set_fake(fake)

    class Inp(BaseModel):
        question: str
        doc: dict

    ctx = RunContext(_loop_spec(), "run-loop-1", base_dir=None)
    from kaya.schemas import DocumentRef

    class In2(BaseModel):
        question: str
        doc: DocumentRef

    final = loop.default_run(In2(question="What current rating?", doc=DocumentRef(path=str(MINI_SPEC))), ctx)
    assert [c["phase"] for c in fake.calls] == ["tools", "tools", "final"]
    assert final.result["answer"] == "800 amperes"
    assert final.result["evidence_id"] == "E1"
    ev, fs, warns = grounding.ground(ctx.evidence, final.findings, ctx.documents, ctx.input_text)
    assert [e.verified for e in ev] == [True, False]
    assert [f.claim for f in fs] == ["The rating is at least 800 A.", "Unsupported claim."]


def test_harness_trap_case_and_scoreboard(state_dir, monkeypatch, tmp_path):
    from evals import harness
    from kaya.engine import config

    monkeypatch.setattr(harness, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setenv("KAYA_TEST_MARK", "outer")
    out = harness.evaluate(["spec_requirements_extractor"], "dev", case_filter="sre_dev_003")
    rec = out["spec_requirements_extractor"][0]
    assert rec["score"]["primary"] == 1.0 and rec["common"]["trap_handled"] is True
    row = harness.summarize("spec_requirements_extractor", "dev", config.profile(), out["spec_requirements_extractor"])
    harness.write_scoreboard([row])
    data = json.loads((tmp_path / "results" / "scoreboard.json").read_text())
    assert "dev|cloud|spec_requirements_extractor" in data["rows"]
    assert (tmp_path / "results" / "scoreboard.md").read_text().count("spec_requirements_extractor") == 1
    with harness.case_env({"KAYA_TEST_MARK": "inner", "KAYA_TEST_NEW": "1"}):
        assert os.environ["KAYA_TEST_MARK"] == "inner"
    assert os.environ["KAYA_TEST_MARK"] == "outer" and "KAYA_TEST_NEW" not in os.environ


def test_scorer_matches_by_ref_parameter_and_converts_units():
    from evals.scorers.spec_requirements_extractor import score

    case = {"kind": "real", "answer_key": {"expected_status": "ok", "section_number": "26 90 00", "requirements": [
        {"section_ref": "26 90 00 2.1.b", "parameter": "enclosure steel thickness", "value": "3", "unit": "mm"},
        {"section_ref": "26 90 00 2.1.a", "parameter": "rated voltage", "value": "480", "unit": "volts"},
        {"section_ref": "26 90 00 3.1", "parameter": "test notice", "value": "10", "unit": "days"}]}}
    env = {"status": "ok", "result": {"section_number": "26 90 00", "requirements": [
        {"section_ref": "26 90 00 2.1.b", "parameter": "steel thickness of enclosure", "value": "0.12", "unit": "inch"},
        {"section_ref": "26 90 00 2.1.a", "parameter": "rated voltage", "value": "240", "unit": "V"}]}}
    s = score(case, env)
    assert s["metrics"]["recall"] == round(2 / 3, 4)
    assert s["metrics"]["value_accuracy"] == 0.5  # 0.12 inch = 3.05 mm (within 3%); 240 V is wrong
    env["status"] = "needs_review"
    assert score(case, env)["primary"] == 0.0


def test_pilot_value_hints_skip_bracketed_options():
    from kaya.specialists.spec_requirements_extractor.hooks import _value_in_text, value_hints

    assert value_hints("rated [15][_____] kV; 200 amperes rms; 10,000 amperes for 0.17 seconds") == [
        "200 amperes", "10,000 amperes", "0.17 seconds"]
    assert value_hints("IEEE C37.20.1 section 7.1.4.1") == []
    assert _value_in_text("10,000", "Short time rating: 10,000 amperes")
    assert not _value_in_text("1000", "Short time rating: 10,000 amperes")


def test_web_fetch_only_allowed_urls(state_dir):
    import pytest

    from kaya.engine import webtools

    ctx = SimpleNamespace(allowed_urls=set(), web_searches=0, pages_fetched=0)
    with pytest.raises(PermissionError):
        webtools.web_fetch("https://example.org/not-from-search", ctx)


def test_timeout_gives_failed_envelope(state_dir, fake_llm):
    from kaya.engine import llm

    def slow(**kwargs):
        raise llm.RunTimeout("deadline")

    llm.set_fake(slow)
    env = run_specialist("spec_requirements_extractor", {"spec_doc": {"path": str(MINI_SPEC)}})
    assert env.status == "failed" and "timed out" in env.handoff.reason


def test_harness_counts_invented_entities():
    from evals.harness import invented_entities

    support = "acme widget co sells the zx-100 breaker"
    env = {"findings": [{"entities": ["ZX-100", "Phantom Corp"]}],
           "result": {"vendors": [{"name": "Acme Widget Co"}, {"name": "Ghost Industries"}], "model": "ZX-100"},
           "warnings": ["F3 removed: entities not found in its evidence or the input: ['Nope Inc']"]}
    out = invented_entities(env, support)
    assert sorted(out[:2]) == ["Ghost Industries", "Phantom Corp"] and len(out) == 3
