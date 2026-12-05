"""Offline tests for #11 country_of_origin_check (FakeLLM, no network)."""
from __future__ import annotations

from kaya.engine.runner import run_specialist

SHEET = """Zed Works, Houston, Texas, USA. Head office.
Valve model VV-7 is manufactured in Mexico.
This model meets Buy American requirements with 62 percent domestic content.
"""


def _case(tmp_path):
    f = tmp_path / "sheet.txt"
    f.write_text(SHEET)
    return {"product": {"item_key": "vv-7", "description": "valve", "manufacturer": "Zed Works", "model": "VV-7"},
            "docs": [{"path": str(f)}]}


def _answer(**kw):
    base = {"docs_cover_product": True}
    base.update(kw)
    return {"parsed": base}


def test_origin_and_claim_verified(tmp_path, state_dir, fake_llm):
    fake_llm.add(_answer(origin_country="Mexico", origin_quote="Valve model VV-7 is manufactured in Mexico.",
                         domestic_quote="meets Buy American requirements with 62 percent domestic content"),
                 specialist="country_of_origin_check", result_model="OriginExtraction")
    env = run_specialist("country_of_origin_check", _case(tmp_path))
    assert env.status == "ok", (env.handoff, env.warnings)
    assert env.result["origin"] == "Mexico" and "62 percent" in env.result["domestic_content_claim"]
    assert len(env.result["evidence_ids"]) == 2 and all(e.verified for e in env.evidence)


def test_country_must_be_in_its_quote_and_quote_must_exist(tmp_path, state_dir, fake_llm):
    fake_llm.add(_answer(origin_country="Canada", origin_quote="Valve model VV-7 is manufactured in Mexico.",
                         domestic_quote="Made entirely in the USA"),
                 specialist="country_of_origin_check", result_model="OriginExtraction")
    env = run_specialist("country_of_origin_check", _case(tmp_path))
    assert env.status == "not_found" and env.result["origin"] is None
    assert env.result["domestic_content_claim"] is None
    assert any("did not verify" in w for w in env.warnings)


def test_nothing_stated_is_not_found(tmp_path, state_dir, fake_llm):
    fake_llm.add(_answer(), specialist="country_of_origin_check", result_model="OriginExtraction")
    env = run_specialist("country_of_origin_check", _case(tmp_path))
    assert env.status == "not_found" and env.result["origin"] is None


def test_other_product_needs_review(tmp_path, state_dir, fake_llm):
    fake_llm.add(_answer(docs_cover_product=False), specialist="country_of_origin_check",
                 result_model="OriginExtraction")
    env = run_specialist("country_of_origin_check", _case(tmp_path))
    assert env.status == "needs_review"


def test_domestic_claim_alone_needs_review(tmp_path, state_dir, fake_llm):
    fake_llm.add(_answer(domestic_quote="meets Buy American requirements with 62 percent domestic content"),
                 specialist="country_of_origin_check", result_model="OriginExtraction")
    env = run_specialist("country_of_origin_check", _case(tmp_path))
    assert env.status == "needs_review" and env.result["origin"] is None
    assert "62 percent" in env.result["domestic_content_claim"]
