"""Scorer for award_memo_writer (#19), Tier 3 (smoke-level in the gate; the key still has `recommended_bidder`).

Primary = mean of: (1) result.recommended_bidder equals answer_key.recommended_bidder (same name matching as
bid_leveling), (2) no number in memo_markdown or any reason text is missing from the case input (the card's rule,
checked with kaya.specialists.award_memo_writer.numbers). Status rules as in evals/scorers/bid_leveling.py: a trap case
scores 1 only on an expected status. passed = primary == 1.0.
"""
from __future__ import annotations

from evals.scorers.bid_leveling import name_match, status_gate
from kaya.specialists.award_memo_writer.numbers import allowed_numbers, unsupported_numbers


def score(case: dict, envelope: dict) -> dict:
    """Recommended bidder match and numbers-in-inputs check."""
    gate = status_gate(case, envelope)
    if gate is not None:
        return gate
    res = envelope.get("result") or {}
    match = 1.0 if name_match(res.get("recommended_bidder"), case["answer_key"].get("recommended_bidder")) else 0.0
    text = (res.get("memo_markdown") or "") + "\n" + "\n".join(r.get("text", "") for r in res.get("reasons", []))
    inp = case.get("input", {})
    bad = unsupported_numbers(text, allowed_numbers(inp), len((inp.get("bid_leveling") or {}).get("bidders", [])))
    nums = 1.0 if not bad else 0.0
    primary = (match + nums) / 2
    return {"primary": primary, "metrics": {"recommended_match": match, "numbers_supported": nums,
                                            "unsupported_numbers": bad, "reasons": len(res.get("reasons", []))},
            "passed": primary == 1.0, "notes": f"award {match:.0f}, unsupported numbers {bad}"}
