"""Commercial terms reviewer (#18): the model reads clauses, Python rates them against terms_checklist.yaml.

run: one model call extracts, per clause, the topic, a verbatim quote and the facts the clause states (numbers and
true/false) plus which checklist high-risk sentences it matches. Python verifies every quote in the document and rates
the risk: numeric and boolean rules are applied in code from the checklist values; the model's matches are used only for
sentences that need judgement (listed in JUDGEMENT).
Risk levels: high = matches a high_risk_if sentence; medium = departs from the acceptable values without matching one;
low = within the acceptable values.
"""
from __future__ import annotations

from functools import lru_cache

import yaml
from pydantic import BaseModel, Field

from kaya.engine import ingest
from kaya.engine.context import Final, RunContext
from kaya.engine.grounding import quote_matches
from kaya.lookups import repo_root
from kaya.specialists.commercial_terms_reviewer.models import Clause, Input, Result

TOPICS = ["payment", "warranty", "liquidated_damages", "liability_cap", "escalation", "validity", "delivery",
          "title_risk", "termination", "indemnity"]
# high_risk_if sentence numbers (1-based) that need reading judgement; the others are decided from the facts in code.
JUDGEMENT = {
    "payment": {3}, "warranty": {2, 3, 4, 5}, "liquidated_damages": {3, 4}, "liability_cap": {2, 3, 4},
    "escalation": {3, 4}, "validity": {2}, "delivery": {1, 2, 3}, "title_risk": {2, 3}, "termination": {1, 3},
    "indemnity": {1, 2, 3},
}
CTX_TOKENS = 12000


class Facts(BaseModel):
    """What one clause states; null when it is silent."""

    payment_days: float | None = Field(default=None, description="Days from invoice or receipt to payment")
    advance_percent: float | None = Field(default=None, description="Percent of price payable in advance")
    advance_secured: bool | None = Field(default=None, description="Advance covered by a payment guarantee or security")
    warranty_months_from_energisation: float | None = Field(default=None, description="Warranty months from energisation")
    warranty_months_from_delivery: float | None = Field(default=None, description="Warranty months from delivery")
    warranty_covers_labour: bool | None = Field(default=None, description="Warranty covers labour as well as parts")
    ld_cap_percent: float | None = Field(default=None, description="Cap on liquidated damages, percent of price")
    ld_rate_stated: bool | None = Field(default=None, description="A rate per period is stated")
    no_liquidated_damages: bool | None = Field(default=None, description="Seller gives no liquidated damages")
    liability_cap_percent: float | None = Field(default=None, description="Liability cap, percent of contract price")
    carve_outs: list[str] = Field(default_factory=list, description="Exceptions to the cap that the clause states, "
                                  "from: death_or_personal_injury, fraud, wilful_default")
    price_fixed: bool | None = Field(default=None, description="Price is fixed, no escalation")
    escalation_names_index: bool | None = Field(default=None, description="Escalation names a published index")
    escalation_has_base_date: bool | None = Field(default=None, description="Escalation states a base date")
    escalation_cap_percent: float | None = Field(default=None, description="Escalation cap, percent")
    validity_days: float | None = Field(default=None, description="Days the quote stays valid")
    delivery_firm: bool | None = Field(default=None, description="A firm date or lead time is stated")
    delivery_terms_named: bool | None = Field(default=None, description="Incoterm or place of delivery is named")
    risk_transfer: str | None = Field(default=None, description="When risk of loss passes: delivery (at delivery to the named place), before_delivery (for example when the goods leave the seller works, are loaded or collected), or after_delivery")
    buyer_can_insure: bool | None = Field(default=None, description="When risk passes before delivery: the buyer can insure the goods")
    buyer_can_terminate_for_breach: bool | None = Field(default=None, description="Buyer may terminate for breach")
    cure_period_stated: bool | None = Field(default=None, description="A cure period is stated")
    cancellation_charge_percent: float | None = Field(default=None, description="Cancellation charge, percent of price")
    charge_linked_to_costs: bool | None = Field(default=None, description="The charge is tied to costs incurred")
    ip_indemnity: bool | None = Field(default=None, description="Seller gives an IP indemnity")
    injury_damage_indemnity: bool | None = Field(default=None, description="Seller indemnifies for injury and damage")
    buyer_indemnifies_seller: bool | None = Field(default=None, description="Buyer indemnifies seller for the seller's own goods or work")


class ExtractedClause(BaseModel):
    """One clause as read by the model."""

    topic: str = Field(description="Checklist topic")
    quote: str = Field(description="Verbatim fragment of the clause")
    source_id: str | None = Field(default=None, description="source_id of the quoted document")
    facts: Facts = Field(default_factory=Facts)
    matched_high_risk: list[int] = Field(default_factory=list, description="Numbers of matched high-risk sentences")
    confidence: float = Field(default=0.8, description="0 to 1")


class ClauseList(BaseModel):
    """All clauses found."""

    clauses: list[ExtractedClause] = Field(default_factory=list)


TASK = ("Return the ClauseList JSON for the document above: one entry per commercial clause, with topic, a verbatim "
        "quote, the facts the clause states and the matched high-risk sentence numbers. Do not rate risk.")


@lru_cache(maxsize=1)
def checklist() -> dict:
    """The house terms checklist."""
    return yaml.safe_load((repo_root() / "data" / "processed" / "terms_checklist.yaml").read_text(encoding="utf-8"))


def checklist_text() -> str:
    """Standards and numbered high-risk sentences for the prompt."""
    out = []
    for t in TOPICS:
        c = checklist()[t]
        sents = "\n".join(f"  {i}. {s}" for i, s in enumerate(c["high_risk_if"], 1))
        out.append(f"{t}: {c['standard']}\n  high-risk sentences:\n{sents}")
    return "\n".join(out)


# ------------------------------------------------------------------ rating (pure Python)

def _lt(v: float | None, limit: float) -> bool:
    return v is not None and v < limit


def rate(topic: str, f: Facts, llm_matches: list[int] | None = None) -> tuple[str, list[str]]:
    """(risk, reasons) for one clause. Reasons are phrased from the checklist."""
    c = checklist()[topic]
    acc, hi = c["acceptable"], c["high_risk_if"]
    high: list[str] = []
    med: list[str] = []

    def H(n: int) -> None:
        high.append(hi[n - 1])

    if topic == "payment":
        if _lt(f.payment_days, acc["min_days"]):
            H(1)
        if f.advance_percent is not None and f.advance_percent > acc["max_advance_percent"] and f.advance_secured is not True:
            H(2)
        if f.payment_days is not None and f.payment_days > acc["max_days"]:
            med.append(f"Payment is due after {f.payment_days:g} days, beyond the acceptable {acc['max_days']} days.")
        if f.advance_percent and f.advance_percent > 0 and f.advance_secured is False and not high:
            med.append("An advance payment is requested without security.")
    elif topic == "warranty":
        e, d = f.warranty_months_from_energisation, f.warranty_months_from_delivery
        e_ok = e is not None and e >= acc["min_months_from_energisation"]
        d_ok = d is not None and d >= acc["min_months_from_delivery"]
        if (e is not None or d is not None) and not (e_ok or d_ok):
            H(1)
        if f.warranty_covers_labour is False:
            H(2)
    elif topic == "liquidated_damages":
        if f.no_liquidated_damages:
            H(1)
        if _lt(f.ld_cap_percent, acc["min_cap_percent"]):
            H(2)
        elif f.ld_cap_percent is not None and f.ld_cap_percent > acc["max_cap_percent"]:
            med.append(f"The liquidated damages cap is {f.ld_cap_percent:g} percent, above the usual {acc['max_cap_percent']} percent.")
        if f.ld_rate_stated is False and not high:
            med.append("No rate for liquidated damages is stated.")
    elif topic == "liability_cap":
        if _lt(f.liability_cap_percent, acc["min_cap_percent_of_price"]):
            H(1)
        elif f.liability_cap_percent is not None:
            missing = [x for x in acc["carve_outs_required"] if x not in (f.carve_outs or [])]
            if missing:
                med.append("The cap lacks the required exceptions: " + ", ".join(missing) + ".")
    elif topic == "escalation":
        if f.price_fixed is not True:
            if f.escalation_names_index is False:
                H(1)
            if f.escalation_cap_percent is None and (f.escalation_names_index is not None or f.price_fixed is False):
                H(2)
            if f.escalation_cap_percent is not None and f.escalation_cap_percent > acc["max_cap_percent"]:
                med.append(f"The escalation cap is {f.escalation_cap_percent:g} percent, above {acc['max_cap_percent']} percent.")
            if f.escalation_has_base_date is False:
                med.append("The escalation clause states no base date.")
    elif topic == "validity":
        if _lt(f.validity_days, acc["min_days"]):
            H(1)
    elif topic == "delivery":
        if f.delivery_firm is False:
            H(1)
        if f.delivery_terms_named is False:
            H(3)
    elif topic == "title_risk":
        if f.risk_transfer == "before_delivery" and f.buyer_can_insure is False:
            H(1)
        elif f.risk_transfer in ("before_delivery", "after_delivery"):
            med.append("Risk or title does not pass at delivery to the named place.")
    elif topic == "termination":
        if f.buyer_can_terminate_for_breach is False:
            H(1)
        if f.cancellation_charge_percent is not None and f.cancellation_charge_percent > acc["max_cancellation_charge_percent"]:
            if f.charge_linked_to_costs is True:
                med.append(f"The cancellation charge is {f.cancellation_charge_percent:g} percent, above "
                           f"{acc['max_cancellation_charge_percent']} percent, but tied to costs incurred.")
            else:
                H(2)
        if f.cure_period_stated is False:
            med.append("No cure period is stated for the buyer's termination right.")
    elif topic == "indemnity":
        if f.buyer_indemnifies_seller:
            H(1)
        if f.ip_indemnity is False:
            H(2)
        if f.injury_damage_indemnity is False:
            med.append("There is no indemnity for injury and property damage.")
    for n in sorted(set(llm_matches or [])):
        if n in JUDGEMENT.get(topic, set()) and 1 <= n <= len(hi) and hi[n - 1] not in high:
            high.append(hi[n - 1])
    if high:
        return "high", high
    if med:
        return "medium", med
    return "low", []


# ------------------------------------------------------------------ run

def _find(docs: dict[str, ingest.Document], quote: str, prefer: str | None):
    for d in sorted(docs.values(), key=lambda d: d.source_id != prefer):
        for u in d.units:
            if u.text and quote_matches(quote, u.text)[0]:
                return d, u
    return None


def run(inp: Input, ctx: RunContext) -> Final:
    """One extraction call, then Python rates every verified clause."""
    doc = ctx.ingest(inp.terms_doc)
    if not any(u.text.strip() for u in doc.units):
        return Final(result=Result(), status="needs_review", reason="the terms document has no extractable text",
                     question="Please provide a text-based copy of the quote or terms.")
    units = ingest.select_units(doc, "payment warranty liquidated damages liability escalation validity delivery title "
                                "risk termination cancellation indemnity", CTX_TOKENS)
    user = (f"<checklist>\n{checklist_text()}\n</checklist>\n{ingest.render_for_llm(doc, units, toc=True)}\n\n{TASK}")
    resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}],
                   result_model=ClauseList, max_tokens=12000, effort="low")
    if resp.parsed is None:
        return Final(result=Result(), status="needs_review", reason="the model returned no readable answer",
                     question="The terms could not be read automatically; please review them by hand.")
    clauses: list[Clause] = []
    findings = []
    dropped = 0
    for x in resp.parsed.clauses:
        if x.topic not in TOPICS or not x.quote.strip():
            continue
        hit = _find(ctx.documents, x.quote, x.source_id)
        if hit is None:
            dropped += 1
            continue
        d, u = hit
        ev = ctx.add_evidence(d.source_id, x.quote.strip(), u.locator, d.title)
        risk, reasons = rate(x.topic, x.facts, x.matched_high_risk)
        std = checklist()[x.topic]["standard"]
        deviation = " ".join(reasons) if reasons else None
        rec = "Acceptable as written." if risk == "low" else f"Negotiate towards the house standard: {std}"
        clauses.append(Clause(topic=x.topic, quoted_text=x.quote.strip(), risk=risk, deviation=deviation,
                              recommendation=rec, evidence_id=ev))
        findings.append(ctx.finding(f"{x.topic}: {risk} risk" + (f" ({deviation})" if deviation else ""), [ev],
                                    min(0.9, max(0.0, x.confidence)), label=risk))
    if dropped:
        ctx.warn(f"{dropped} clause(s) were dropped because their quote could not be found in the document")
    if not clauses:
        return Final(result=Result(), status="not_found",
                     reason="no commercial terms on the checklist topics were found in the document")
    missing = [t for t in TOPICS if t not in {c.topic for c in clauses}]
    if missing:
        absent_high = [t for t in missing if any("not stated" in x or x.startswith("No validity") for x in checklist()[t]["high_risk_if"])]
        other = [t for t in missing if t not in absent_high]
        if absent_high:
            ctx.warn("HIGH RISK by checklist (absence is itself high risk): the document states nothing on "
                     + ", ".join(absent_high))
        if other:
            ctx.warn("topics not covered by the document: " + ", ".join(other))
    return Final(result=Result(clauses=clauses), findings=findings)


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """Drop clauses whose evidence does not verify."""
    res = final.result
    if isinstance(res, Result) and res.clauses:
        ok = ctx.verified_evidence_ids()
        kept = [c for c in res.clauses if c.evidence_id in ok]
        if len(kept) < len(res.clauses):
            ctx.warn(f"{len(res.clauses) - len(kept)} clause(s) removed: citation could not be verified")
            res.clauses = kept
    return final
