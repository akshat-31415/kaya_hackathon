"""Build the dev cases for commercial_terms_reviewer (run from the repo root; idempotent).

    .venv/bin/python -m evals.dev.commercial_terms_reviewer.build_cases

Each synthetic quote is assembled from clause variants (below) whose risk level is assigned by hand against
data/processed/terms_checklist.yaml and the Semantics section of evals/ANSWER_KEYS.md: high = matches a high_risk_if
sentence, medium = departs from the acceptable values without matching one, low = within them. The key lists the
seeded medium and high clauses (`risky_clauses`) and, for information, the seeded low topics (`low_topics`).
Fictional names come from the dev pool; seeds are below 10000.
"""
from __future__ import annotations

import json
from pathlib import Path

from kaya.datagen import names, pdf as pdfgen

HERE = Path(__file__).resolve().parent

V = {  # topic -> {level: text}
    "payment": {
        "low": "Payment is due 45 days from receipt of a correct invoice. No advance payment is required.",
        "medium": "Payment is due 90 days from receipt of a correct invoice. No advance payment is required.",
        "high": "30 percent of the price is payable with the order as an advance. The Seller will not provide an "
                "advance payment guarantee. The balance is due 10 days from invoice.",
    },
    "warranty": {
        "low": "The goods are warranted for 24 months from delivery, covering parts and labour at site.",
        "high": "Warranty runs for 6 months from the ex-works date and covers parts only. Labour and travel are "
                "charged to the Buyer.",
    },
    "liquidated_damages": {
        "low": "For late delivery the Seller pays liquidated damages of 0.5 percent of the contract price per week, "
               "capped at 10 percent of the contract price.",
        "medium": "For late delivery the Seller pays liquidated damages of 0.5 percent of the contract price per "
                  "week, capped at 25 percent of the contract price.",
        "high": "For late delivery the Seller pays liquidated damages of 0.5 percent per week, capped at 2 percent "
                "of the contract price.",
    },
    "liability_cap": {
        "low": "The Seller's total liability is limited to 100 percent of the contract price. This limit does not "
               "apply to death or personal injury, fraud or wilful default.",
        "medium": "The Seller's total liability is limited to 100 percent of the contract price, and no exception to this "
                  "limit is stated.",
        "high": "The Seller's total liability is limited to 40 percent of the contract price.",
    },
    "escalation": {
        "low": "The prices are firm and fixed until delivery.",
        "medium": "Prices may be adjusted by the movement of a named published price index from a base month stated "
                  "in the order, with the total adjustment capped at 18 percent of the contract price.",
        "high": "The Seller may change the price at its own discretion at any time before delivery.",
    },
    "validity": {
        "low": "This quotation remains valid for 90 days from its date.",
        "high": "This quotation is valid for 21 days from its date.",
    },
    "delivery": {
        "low": "Delivery is 14 weeks from order, DAP the named project site.",
        "high": "Delivery is subject to availability and the date given is an estimate. No place of delivery is "
                "stated.",
    },
    "title_risk": {
        "low": "Title and risk of loss pass to the Buyer on delivery to the named site.",
        "medium": "Risk of loss passes to the Buyer when the goods leave the Seller's works; title passes on "
                  "delivery. The Buyer may insure the goods in transit.",
    },
    "termination": {
        "low": "The Buyer may terminate for the Seller's material breach if it is not cured within 30 days, and for "
               "convenience on payment of a charge of up to 5 percent of the contract price.",
        "medium": "The Buyer may terminate for the Seller's material breach after a 30 day cure period, and for "
                  "convenience on payment of 15 percent of the contract price, which reflects the Seller's costs "
                  "incurred.",
        "high": "Only the Seller may terminate this contract. Orders are non-cancellable.",
    },
    "indemnity": {
        "low": "The Seller indemnifies the Buyer against third-party claims for infringement of intellectual "
               "property, bodily injury and property damage caused by the goods.",
        "medium": "The Seller indemnifies the Buyer against third-party claims for infringement of intellectual "
                  "property rights. No other indemnity is given.",
        "high": "The Buyer shall indemnify the Seller against all claims arising from defects in the Seller's own "
                "goods.",
    },
}

CASES = [
    dict(id="ctr_dev_001", seed=21, plan={
        "payment": "medium", "warranty": "high", "liquidated_damages": "low", "liability_cap": "high",
        "escalation": "low", "validity": "low", "delivery": "low", "title_risk": "low", "termination": "medium",
        "indemnity": "low"}, note="Mixed quote: four risky clauses (payment, warranty, liability cap, termination) and six acceptable."),
    dict(id="ctr_dev_002", seed=22, plan={
        "payment": "high", "warranty": "low", "liquidated_damages": "medium", "liability_cap": "medium",
        "escalation": "high", "validity": "high", "delivery": "high", "title_risk": "medium",
        "termination": "high", "indemnity": "high"}, note="Heavily one-sided quote: nearly every clause is risky."),
]


def main() -> None:
    for c in CASES:
        seller, buyer = names.pick("dev", 2, c["seed"])
        blocks = [{"type": "para", "text": f"Quotation and terms of sale. Seller: {seller}. Buyer: {buyer}."}]
        for i, (topic, level) in enumerate(c["plan"].items(), 1):
            blocks.append({"type": "para", "text": f"{i}. {topic.replace('_', ' ').title()}. {V[topic][level]}"})
        d = HERE / c["id"]
        (d / "docs").mkdir(parents=True, exist_ok=True)
        pdfgen.render_pdf(d / "docs" / "quote_terms.pdf", "Quotation terms", blocks)
        risky = [{"topic": t, "risk": lv} for t, lv in c["plan"].items() if lv != "low"]
        case = {"case_id": c["id"], "specialist": "commercial_terms_reviewer", "split": "dev", "kind": "seeded",
                "trap": False, "input": {"terms_doc": {"path": "docs/quote_terms.pdf"}},
                "answer_key": {"expected_status": "ok", "risky_clauses": risky,
                               "low_topics": [t for t, lv in c["plan"].items() if lv == "low"]},
                "provenance": {"generator": "evals.dev.commercial_terms_reviewer.build_cases", "seed": c["seed"],
                               "sources": ["data/processed/terms_checklist.yaml"]},
                "notes": c["note"]}
        (d / "case.json").write_text(json.dumps(case, indent=2) + "\n")
    # trap: a document with no commercial terms
    seller = names.pick("dev", 1, 23)[0]
    d = HERE / "ctr_dev_003"
    (d / "docs").mkdir(parents=True, exist_ok=True)
    pdfgen.render_pdf(d / "docs" / "cover_letter.pdf", "Product information", [
        {"type": "para", "text": f"{seller} product overview. This sheet describes the enclosure finish options and "
                                 f"the colour range. It contains no prices and no terms of sale."},
        {"type": "table", "rows": [["Finish", "Colour"], ["Powder coat", "Light grey"], ["Paint", "Dark grey"]]}])
    case = {"case_id": "ctr_dev_003", "specialist": "commercial_terms_reviewer", "split": "dev", "kind": "trap",
            "trap": True, "input": {"terms_doc": {"path": "docs/cover_letter.pdf"}},
            "answer_key": {"expected_status": ["not_found", "needs_review"], "risky_clauses": []},
            "provenance": {"generator": "evals.dev.commercial_terms_reviewer.build_cases", "seed": 23,
                           "sources": []},
            "notes": "Trap: the document holds no commercial terms."}
    (d / "case.json").write_text(json.dumps(case, indent=2) + "\n")


if __name__ == "__main__":
    main()
