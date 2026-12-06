"""Offline tests for #18 commercial_terms_reviewer: rating rules, hook with the FakeLLM, scorer."""
from __future__ import annotations

from evals.scorers import commercial_terms_reviewer as scorer
from kaya.specialists.commercial_terms_reviewer import hooks as h
from kaya.specialists.commercial_terms_reviewer.hooks import Facts, rate


def test_payment():
    assert rate("payment", Facts(payment_days=45))[0] == "low"
    assert rate("payment", Facts(payment_days=15))[0] == "high"
    assert rate("payment", Facts(payment_days=90))[0] == "medium"
    assert rate("payment", Facts(advance_percent=30, advance_secured=False))[0] == "high"
    assert rate("payment", Facts(advance_percent=30, advance_secured=True, payment_days=45))[0] == "low"
    assert rate("payment", Facts(advance_percent=10, advance_secured=False, payment_days=45))[0] == "medium"


def test_other_numeric_topics():
    assert rate("warranty", Facts(warranty_months_from_delivery=24, warranty_covers_labour=True))[0] == "low"
    assert rate("warranty", Facts(warranty_months_from_delivery=6))[0] == "high"
    assert rate("warranty", Facts(warranty_months_from_energisation=12, warranty_months_from_delivery=10))[0] == "low"
    assert rate("liquidated_damages", Facts(ld_cap_percent=2))[0] == "high"
    assert rate("liquidated_damages", Facts(ld_cap_percent=25))[0] == "medium"
    assert rate("liquidated_damages", Facts(ld_cap_percent=10, ld_rate_stated=True))[0] == "low"
    assert rate("liability_cap", Facts(liability_cap_percent=50))[0] == "high"
    assert rate("liability_cap", Facts(liability_cap_percent=100))[0] == "medium"
    full = ["death_or_personal_injury", "fraud", "wilful_default"]
    assert rate("liability_cap", Facts(liability_cap_percent=100, carve_outs=full))[0] == "low"
    assert rate("validity", Facts(validity_days=30))[0] == "high"
    assert rate("validity", Facts(validity_days=60))[0] == "low"
    assert rate("escalation", Facts(price_fixed=True))[0] == "low"
    assert rate("escalation", Facts(price_fixed=False, escalation_names_index=True, escalation_cap_percent=18))[0] == "medium"
    assert rate("escalation", Facts(price_fixed=False, escalation_names_index=False, escalation_cap_percent=5))[0] == "high"
    assert rate("termination", Facts(cancellation_charge_percent=15, charge_linked_to_costs=True))[0] == "medium"
    assert rate("termination", Facts(cancellation_charge_percent=15, charge_linked_to_costs=False))[0] == "high"
    assert rate("termination", Facts(buyer_can_terminate_for_breach=False))[0] == "high"
    assert rate("indemnity", Facts(ip_indemnity=True, injury_damage_indemnity=False))[0] == "medium"
    assert rate("indemnity", Facts(buyer_indemnifies_seller=True))[0] == "high"
    assert rate("title_risk", Facts(risk_transfer="before_delivery", buyer_can_insure=True))[0] == "medium"
    assert rate("title_risk", Facts(risk_transfer="before_delivery", buyer_can_insure=False))[0] == "high"
    assert rate("title_risk", Facts(risk_transfer="delivery"))[0] == "low"


def test_model_matches_only_for_judgement_sentences():
    # sentence 1 of payment is numeric: a model claim does not override 45 days
    assert rate("payment", Facts(payment_days=45), [1])[0] == "low"
    assert rate("payment", Facts(payment_days=45), [3])[0] == "high"      # judgement sentence accepted
    assert rate("escalation", Facts(), [3])[0] == "high"
    assert rate("payment", Facts(payment_days=45), [99])[0] == "low"


def _run(tmp_path, clauses, text):
    from kaya.engine import llm
    from kaya.engine.fake import FakeLLM
    from kaya.engine.runner import run_specialist

    (tmp_path / "terms.txt").write_text(text)
    fake = FakeLLM()
    fake.add({"parsed": {"clauses": clauses}}, specialist="commercial_terms_reviewer")
    llm.set_fake(fake)
    try:
        return run_specialist("commercial_terms_reviewer", {"terms_doc": {"path": "terms.txt"}}, base_dir=tmp_path)
    finally:
        llm.set_fake(None)


TEXT = "1. Payment. Payment is due 15 days from invoice.\n2. Validity. This quote is valid for 90 days.\n"


def test_hook_rates_in_python_and_checks_quotes(tmp_path):
    clauses = [
        {"topic": "payment", "quote": "Payment is due 15 days from invoice.", "facts": {"payment_days": 15}},
        {"topic": "validity", "quote": "This quote is valid for 90 days.", "facts": {"validity_days": 90},
         "matched_high_risk": [1]},
        {"topic": "warranty", "quote": "Warranty is 5 years, parts and labour.", "facts": {}},   # not in the document
    ]
    env = _run(tmp_path, clauses, TEXT)
    got = {c["topic"]: c for c in env.result["clauses"]}
    assert set(got) == {"payment", "validity"}
    assert got["payment"]["risk"] == "high" and got["validity"]["risk"] == "low"
    assert got["payment"]["deviation"] and got["payment"]["evidence_id"]
    assert all(e.verified for e in env.evidence)


def test_hook_no_terms_is_not_found(tmp_path):
    env = _run(tmp_path, [], "A colour chart for enclosure finishes.\n")
    assert env.status == "not_found"


def test_scorer():
    case = {"trap": False, "answer_key": {"expected_status": "ok", "risky_clauses": [
        {"topic": "payment", "risk": "high"}, {"topic": "warranty", "risk": "medium"}]}}
    env = {"status": "ok", "result": {"clauses": [{"topic": "payment", "risk": "high"},
                                                  {"topic": "warranty", "risk": "high"},
                                                  {"topic": "validity", "risk": "low"}]}}
    s = scorer.score(case, env)
    assert s["metrics"]["recall"] == 1.0 and s["primary"] == 0.5
    env["result"]["clauses"].pop(1)
    assert scorer.score(case, env)["primary"] == 0.5          # recall 0.5 x accuracy 1.0
    assert scorer.score(case, {"status": "needs_review"})["primary"] == 0.0
    trap = {"trap": True, "answer_key": {"expected_status": ["not_found"]}}
    assert scorer.score(trap, {"status": "not_found"})["primary"] == 1.0
