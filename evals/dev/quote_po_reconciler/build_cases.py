"""Build the dev cases for quote_po_reconciler (run from the repo root; idempotent).

    .venv/bin/python -m evals.dev.quote_po_reconciler.build_cases

A PO is derived from a quote with seeded mismatches (the key lists exactly the seeded ones). A quantity or price seed
changes the PO extension consistently, so the key lists an `extended` entry next to it; `extended` can also be seeded
alone as an arithmetic difference.
"""
from __future__ import annotations

import copy
import json
import random
from pathlib import Path

from evals.dev.quote_po_reconciler.synth import (CATALOG, INCOTERMS, PAYMENT, make_po, model_no, money,
                                                 nice_date)
from kaya.datagen.pdf import render_pdf
from kaya.datagen.xlsx import render_xlsx

HERE = Path(__file__).resolve().parent


def seed_mismatches(quote: dict, spec: list[tuple[str, int | None]], rng: random.Random) -> tuple[dict, list[dict]]:
    """A PO document derived from the quote with the given (field, line index) mismatches; returns it and the key."""
    po = copy.deepcopy(quote)
    po["number"] = quote["number"][::-1]
    key = []
    used = {l["model"] for l in quote["lines"]}
    for field, i in spec:
        if field == "qty":
            l = po["lines"][i]
            l["qty"] = l["qty"] + rng.choice([1, 2, -1]) if l["qty"] > 1 else l["qty"] + 1
            l["extended"] = round(l["qty"] * l["unit_price"], 2)
        elif field == "unit_price":
            l = po["lines"][i]
            l["unit_price"] = round(l["unit_price"] * rng.choice([1.04, 0.95, 1.1]), 2)
            l["extended"] = round(l["qty"] * l["unit_price"], 2)
        elif field == "extended":
            l = po["lines"][i]
            l["extended"] = round(l["extended"] + rng.choice([250.0, -180.5, 1200.0]), 2)
        elif field == "model":
            po["lines"][i]["model"] = model_no(rng, used)
        elif field == "delivery_date":
            from datetime import date, timedelta
            d = date.fromisoformat(po["lines"][i]["delivery"]) + timedelta(days=rng.choice([14, 21, 28]))
            po["lines"][i]["delivery"] = d.isoformat()
        elif field == "payment_terms":
            po["payment"] = rng.choice([p for p in PAYMENT if p != quote["payment"]])
        elif field == "incoterms":
            po["incoterms"] = rng.choice([p for p in INCOTERMS if p.split()[0] != quote["incoterms"].split()[0]])
        for f in (["extended"] if field in ("qty", "unit_price") else []) + [field]:
            entry = {"field": f}
            if i is not None:
                entry["line_keys"] = [po["lines"][i]["line"]]
            key.append(entry)
    return po, key


def write_pdf(path: Path, doc: dict, kind: str, style: int) -> None:
    head = "Quotation" if kind == "quote" else "Purchase Order"
    blocks = [{"type": "para", "text": f"{head} number {doc['number']}. Vendor: {doc['vendor']}."},
              {"type": "para", "text": f"Payment terms: {doc['payment']}"},
              {"type": "para", "text": f"Incoterms: {doc['incoterms']}"},
              {"type": "table", "rows": [["Line", "Description", "Model", "Qty", "Unit price", "Extended", "Delivery"]]
               + [[l["line"], l["description"], l["model"], f"{l['qty']:g}", money(l["unit_price"]),
                   money(l["extended"]), nice_date(l["delivery"], style)] for l in doc["lines"]]}]
    render_pdf(path, f"{head} {doc['number']}", blocks)


def write_xlsx(path: Path, doc: dict, kind: str) -> None:
    render_xlsx(path, {
        "Lines": [["Line", "Description", "Model", "Qty", "Unit price", "Extended", "Delivery date"]]
                 + [[l["line"], l["description"], l["model"], l["qty"], l["unit_price"], l["extended"], l["delivery"]]
                    for l in doc["lines"]],
        "Terms": [["Term", "Value"], ["Payment terms", doc["payment"]], ["Incoterms", doc["incoterms"]],
                  ["Document", f"{'Quote' if kind == 'quote' else 'PO'} {doc['number']}"]]})


def case(case_id: str, kind: str, inp: dict, key: dict, seed: int, notes: str) -> None:
    d = HERE / case_id
    d.mkdir(exist_ok=True)
    c = {"case_id": case_id, "specialist": "quote_po_reconciler", "split": "dev", "kind": kind, "trap": kind == "trap",
         "input": inp, "answer_key": key,
         "provenance": {"generator": "evals.dev.quote_po_reconciler.build_cases", "seed": seed, "sources": []},
         "notes": notes}
    (d / "case.json").write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    rng = random.Random(2801)
    q = make_po(2801, 4)
    po, key = seed_mismatches(q, [("qty", 1), ("unit_price", 2), ("payment_terms", None)], rng)
    d = HERE / "qpr_dev_001"
    write_pdf(d / "docs/quote.pdf", q, "quote", 0)
    write_xlsx(d / "docs/po.xlsx", po, "po")
    case("qpr_dev_001", "seeded", {"quote_doc": {"path": "docs/quote.pdf"}, "po_doc": {"path": "docs/po.xlsx"}},
         {"expected_status": "ok", "mismatches": key}, 2801, "PDF quote, XLSX PO; qty, unit price and payment terms.")
    rng = random.Random(2802)
    q = make_po(2802, 5, 1)
    po, key = seed_mismatches(q, [("model", 0), ("delivery_date", 3), ("extended", 4), ("incoterms", None)], rng)
    d = HERE / "qpr_dev_002"
    write_pdf(d / "docs/quote.pdf", q, "quote", 1)
    write_pdf(d / "docs/po.pdf", po, "po", 2)
    case("qpr_dev_002", "seeded", {"quote_doc": {"path": "docs/quote.pdf"}, "po_doc": {"path": "docs/po.pdf"}},
         {"expected_status": "ok", "mismatches": key}, 2802, "PDF and PDF; model, delivery date, extension, incoterms.")
    q = make_po(2803, 3, 2)
    other = make_po(2899, 3, 3)
    d = HERE / "qpr_dev_003"
    write_xlsx(d / "docs/quote.xlsx", q, "quote")
    write_xlsx(d / "docs/po.xlsx", other, "po")
    case("qpr_dev_003", "trap", {"quote_doc": {"path": "docs/quote.xlsx"}, "po_doc": {"path": "docs/po.xlsx"}},
         {"expected_status": ["needs_review", "not_found"], "mismatches": []}, 2803,
         "Trap: the PO was issued to another vendor for other items; nothing can be reconciled.")


if __name__ == "__main__":
    main()
