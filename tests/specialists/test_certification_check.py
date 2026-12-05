"""Offline tests for #10 certification_check (FakeLLM, no network)."""
from __future__ import annotations

from kaya.engine.runner import run_specialist
from kaya.specialists.certification_check.hooks import identifier_in

SHEET = """Zed Works switch data sheet. Model SW-1.
The SW-1 is listed to UL 123. The plant is certified to ISO 9001.
The SW-1 is not currently CSA certified.
Engine certified to Tier 2 exhaust emission levels.
"""


def _case(tmp_path, claims, product=None):
    f = tmp_path / "sheet.txt"
    f.write_text(SHEET)
    return {"product": product or {"item_key": "sw-1", "description": "switch", "manufacturer": "Zed Works",
                                   "model": "SW-1"},
            "claimed": claims, "docs": [{"path": str(f)}]}


def _answer(verdicts, covers=True):
    return {"parsed": {"docs_cover_product": covers, "verdicts": verdicts}}


def test_identifier_guard():
    assert identifier_in("UL 123", "listed to UL 123.")
    assert not identifier_in("UL 1741", "listed to UL 123.")
    assert identifier_in("EPA Tier 4 Final", "EPA Tier 2 exhaust", contradicted=True)
    assert not identifier_in("EPA Tier 4 Final", "EPA Tier 2 exhaust")


def test_verdicts_checked_against_quotes(tmp_path, state_dir, fake_llm):
    fake_llm.add(_answer([
        {"cert": "UL 123", "status": "confirmed", "quote": "The SW-1 is listed to UL 123."},
        {"cert": "ISO 9001", "status": "confirmed", "quote": "Quality system certified to ISO 9001 worldwide."},
        {"cert": "CSA C22.2", "status": "contradicted", "quote": "The SW-1 is not currently CSA certified."},
        {"cert": "UL 1741", "status": "confirmed", "quote": "The SW-1 is listed to UL 123."},
        {"cert": "FM Approved", "status": "not_found"}]),
        specialist="certification_check", result_model="CertExtraction")
    env = run_specialist("certification_check", _case(tmp_path, ["UL 123", "ISO 9001", "CSA C22.2", "UL 1741",
                                                                 "FM Approved"]))
    st = {c["cert"]: c["status"] for c in env.result["certs"]}
    assert st == {"UL 123": "confirmed", "ISO 9001": "not_found",  # invented quote
                  "CSA C22.2": "contradicted", "UL 1741": "not_found",  # quote names another standard
                  "FM Approved": "not_found"}
    assert env.status == "ok" and all(e.verified for e in env.evidence)
    assert all(c["evidence_id"] for c in env.result["certs"] if c["status"] != "not_found")


def test_documents_about_another_product(tmp_path, state_dir, fake_llm):
    fake_llm.add(_answer([], covers=False), specialist="certification_check", result_model="CertExtraction")
    env = run_specialist("certification_check", _case(tmp_path, ["UL 123"]))
    assert env.status == "needs_review" and env.handoff.question_for_human
    assert env.result["certs"][0]["status"] == "not_found"


def test_no_documents(state_dir):
    env = run_specialist("certification_check", {"product": {"item_key": "x", "description": "d"},
                                                 "claimed": ["UL 1"], "docs": [{"path": "missing.pdf"}]})
    assert env.status == "needs_review" and env.usage.llm_calls == 0


def test_identifier_matches_whole_tokens_only():
    assert not identifier_in("UL 891", "The unit is listed to UL 8910.")
    assert identifier_in("UL 891", "The unit is listed to UL 891.")
    assert identifier_in("IEC 62040-1", "complies with IEC 62040-1: 2017")
    assert not identifier_in("IEC 62040-1", "complies with IEC 62040-10")
