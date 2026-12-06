"""Scorer for negotiation_brief (#20), Tier 3.

Primary = share of answer_key.bidders that have a per_bidder entry (same name matching as bid_leveling) with at least one
ask and at least one leverage point, times 0 if any number in the brief is missing from the case input (the memo rule
applied here too, plus differences between leveled totals and between leveled and base totals that Python
computes (`derived_numbers`); checked with kaya.specialists.award_memo_writer.numbers), else 1. The rubric text is for the LLM judge
(evals/judge.py) and is not graded here. Status rules as in evals/scorers/bid_leveling.py. passed = primary == 1.0.
"""
from __future__ import annotations

from evals.scorers.bid_leveling import name_match, status_gate
from kaya.specialists.award_memo_writer.numbers import allowed_numbers, derived_numbers, unsupported_numbers


def score(case: dict, envelope: dict) -> dict:
    """Coverage of the expected bidders, zero when invented numbers appear."""
    gate = status_gate(case, envelope)
    if gate is not None:
        return gate
    res = envelope.get("result") or {}
    briefs = res.get("per_bidder", []) or []
    want = case["answer_key"].get("bidders", [])
    covered = sum(1 for b in want if any(name_match(x.get("bidder"), b) and x.get("asks") and x.get("leverage_points")
                                         for x in briefs))
    coverage = covered / len(want) if want else 1.0
    text = "\n".join(s for x in briefs for s in list(x.get("asks", [])) + list(x.get("leverage_points", [])))
    inp = case.get("input", {})
    lev = inp.get("bid_leveling") or {}
    bad = unsupported_numbers(text, allowed_numbers(inp) | derived_numbers(lev), len(lev.get("bidders", [])))
    primary = 0.0 if bad else coverage
    return {"primary": primary, "metrics": {"bidder_coverage": coverage, "unsupported_numbers": bad,
                                            "rubric": case["answer_key"].get("rubric")},
            "passed": primary == 1.0, "notes": f"covered {covered}/{len(want)}, unsupported numbers {bad}"}
