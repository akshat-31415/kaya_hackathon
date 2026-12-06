"""Build the dev cases for price_escalation_analyzer (run from the repo root; idempotent).

    .venv/bin/python -m evals.dev.price_escalation_analyzer.build_cases

Clause PDFs are rendered from the case definitions below with fictional dev-pool names (seeds < 10000) and real index
values from data/processed/bls_series.json (dev series only: WPU1174 and PCU335311335311, see data/splits.yaml). The
answer key is computed here by a separate implementation of the card's formula (plan.md 13):
justified_pct = clip((I_adj / I_base - 1) x share, floor, cap), applied only when the move exceeds the threshold.
"""
from __future__ import annotations

import json
from pathlib import Path

from kaya.datagen import names, pdf as pdfgen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DATA = json.loads((ROOT / "data/processed/bls_series.json").read_text())["series"]
DEV_SERIES = ("WPU1174", "PCU335311335311")
DESC = {
    "WPU1174": "the Producer Price Index for Transformers and power regulators",
    "PCU335311335311": "the Producer Price Index for Power, distribution, and specialty transformer manufacturing "
                       "(NAICS 335311)",
}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def month_name(p: str) -> str:
    return f"{MONTHS[int(p[5:7]) - 1]} {p[:4]}"


def value(series: str, period: str) -> float | None:
    for pt in DATA[series]["points"]:
        if pt["period"] == period:
            return pt["value"]
    return None


def key_for(c: dict) -> dict:
    """Independent computation of the expected result."""
    ib, ia = value(c["series"], c["base"]), value(c["series"], c["adj"])
    move = (ia / ib - 1) * 100
    if c.get("threshold") is not None and abs(move) <= c["threshold"]:
        pct = 0.0
    else:
        pct = move * c["share"] / 100
        if c.get("cap") is not None:
            pct = min(pct, c["cap"])
        if c.get("floor") is not None:
            pct = max(pct, c["floor"])
    amount = round(c["price"] * pct / 100, 2)
    req = c["price"] * c["req_pct"] / 100
    if req <= amount * 1.01 + 0.005:
        verdict = "justified" if amount > 0.005 else "not_justified"
    else:
        verdict = "partially_justified" if amount > 0.005 else "not_justified"
    return {"verdict": verdict, "justified_pct": round(pct, 6), "justified_amount": amount, "series_id": c["series"],
            "index_move_pct": round(move, 4)}


def clause_blocks(c: dict, buyer: str, seller: str) -> list[dict]:
    idx = DESC.get(c["series"], c.get("desc"))
    if c.get("with_id"):
        idx += f" (series {c['series']})"
    base = (f"the index for {month_name(c['base'])}" if c.get("base_explicit", True)
            else "the index for the month in which the base date of the purchase order falls")
    adj = (f"the index for {month_name(c['adj'])}" if c.get("adj_explicit", True)
           else "the index for the calendar month in which the Seller submits its price adjustment claim")
    paras = [
        f"Purchase order terms between {buyer} (Buyer) and {seller} (Seller).",
        f"Clause 14.1 Price adjustment. The contract price is firm except for the adjustment in this clause. The "
        f"adjustment is measured by {idx}. The base index is {base}. The adjusted index is {adj}.",
        f"Clause 14.2 Adjustable share. {c['share']:g} percent of the contract price is subject to adjustment; the "
        f"remainder is firm.",
    ]
    if c.get("threshold") is not None:
        paras.append(f"Clause 14.3 Threshold. No adjustment is made unless the index moves by more than "
                     f"{c['threshold']:g} percent between the base index and the adjusted index. If it does, the whole "
                     f"movement counts.")
    lim = []
    if c.get("cap") is not None:
        lim.append(f"The total adjustment shall not exceed {c['cap']:g} percent of the contract price.")
    if c.get("floor") is not None:
        lim.append(f"The total adjustment shall not be less than {c['floor']:g} percent of the contract price.")
    if lim:
        paras.append("Clause 14.4 Limits. " + " ".join(lim))
    paras.append("Clause 14.5 Claims. The Seller shall submit any claim in writing with the index values relied on.")
    return [{"type": "para", "text": t} for t in paras]


CASES = [
    # id, definition
    dict(id="pe_dev_001", seed=11, series="WPU1174", base="2024-03", adj="2026-06", share=60, cap=12, floor=0,
         threshold=2, price=250000.0, req_pct=6.0, po_base="2024-03-15", claim_date="2026-07-02", with_id=True,
         cited="WPU1174", note="Partially justified: the claim exceeds the share-weighted move; threshold met."),
    dict(id="pe_dev_002", seed=12, series="PCU335311335311", base="2024-09", adj="2026-10", share=100, cap=5,
         floor=0, threshold=None, price=480000.0, req_pct=5.0, po_base="2024-09-30", claim_date="2026-10-20",
         adj_explicit=False, cited=None, note="Cap binds; adjustment month is the claim month; claim equals the cap."),
    dict(id="pe_dev_003", seed=13, series="WPU1174", base="2025-06", adj="2026-01", share=70, cap=8, floor=0,
         threshold=4, price=120000.0, req_pct=3.0, po_base="2025-06-10", claim_date="2026-02-05", base_explicit=False,
         cited=None, note="Move below the 4 percent threshold: nothing is justified; base is the PO base date month."),
    dict(id="pe_dev_004", seed=14, series="PCU335311335311", base="2024-03", adj="2026-06", share=50, cap=8, floor=0,
         threshold=2, price=300000.0, req_pct=3.0, po_base="2024-09-15", claim_date="2026-07-01", cited=None,
         trap="Wrong base month: the clause base month differs from the PO base date month.",
         expected=["needs_review"]),
    dict(id="pe_dev_005", seed=15, series="WPU1174", base="2024-03", adj="2026-06", share=60, cap=10, floor=0,
         threshold=2, price=200000.0, req_pct=4.0, po_base="2024-03-20", claim_date="2026-07-03",
         cited="PCU335311335311",
         trap="Wrong index cited: the claim relies on a different series than the clause names.",
         expected=["needs_review"]),
    dict(id="pe_dev_006", seed=16, series="PCU335311335311", base="2025-01", adj="2027-03", share=80, cap=9, floor=0,
         threshold=1, price=350000.0, req_pct=4.5, po_base="2025-01-12", claim_date="2027-03-10", adj_explicit=True,
         cited=None, trap="Claim period beyond the available index data (data ends 2026-10).",
         expected=["needs_review", "not_found"]),
    dict(id="pe_dev_007", seed=17, series=None, desc="the Producer Price Index for Fabricated structural steel for "
         "buildings", base="2024-03", adj="2026-06", share=60, cap=10, floor=0, threshold=2, price=150000.0,
         req_pct=4.0, po_base="2024-03-05", claim_date="2026-07-01", cited=None,
         trap="The clause names an index that is not in the available series.", expected=["needs_review", "not_found"]),
]


def main() -> None:
    for c in CASES:
        buyer, seller = names.pick("dev", 2, c["seed"])
        text_blocks = clause_blocks(c, buyer, seller)
        d = HERE / c["id"]
        (d / "docs").mkdir(parents=True, exist_ok=True)
        pdfgen.render_pdf(d / "docs" / "escalation_clause.pdf", "Price adjustment terms", text_blocks)
        trap = "trap" in c
        if trap:
            key = {"expected_status": c["expected"], "verdict": None, "justified_pct": None, "justified_amount": None,
                   "series_id": None}
        else:
            key = {"expected_status": "ok", **key_for(c)}
        claim = {"requested_pct": c["req_pct"], "claim_date": c["claim_date"], "cited_index": c["cited"]}
        case = {"case_id": c["id"], "specialist": "price_escalation_analyzer", "split": "dev",
                "kind": "trap" if trap else "synthetic", "trap": trap,
                "input": {"po_line": {"original_price": c["price"], "currency": "USD", "base_date": c["po_base"]},
                          "claim": claim, "clause_doc": {"path": "docs/escalation_clause.pdf"}},
                "answer_key": key,
                "provenance": {"generator": "evals.dev.price_escalation_analyzer.build_cases", "seed": c["seed"],
                               "sources": ["data/processed/bls_series.json"]},
                "notes": c.get("trap") or c["note"]}
        (d / "case.json").write_text(json.dumps(case, indent=2) + "\n")
        print(c["id"], key)


if __name__ == "__main__":
    main()
