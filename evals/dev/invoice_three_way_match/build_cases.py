"""Build the dev cases for invoice_three_way_match (run from the repo root; idempotent).

    .venv/bin/python -m evals.dev.invoice_three_way_match.build_cases

Invoices are rendered from our own POs and receipts with seeded discrepancies; the key lists the seeded kinds. Invoice
totals are built from the printed line amounts and tax (so a seeded extension error does not by itself imply a total
error); a seeded total error adds a fixed offset. The trap is an invoice that names a different PO number.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from evals.dev.delivery_document_matcher.build_cases import make_pos, po_input
from evals.dev.quote_po_reconciler.synth import CATALOG, model_no, money
from kaya.datagen.pdf import render_pdf
from kaya.datagen.xlsx import render_xlsx

HERE = Path(__file__).resolve().parent


def build_invoice(po: dict, plan: dict, rng: random.Random):
    """Invoice rows plus the receipt for a PO; plan maps line index -> seeded kind or None."""
    rows, receipt, kinds = [], [], set()
    used = {l["model"] for l in po["lines"]}
    for i, l in enumerate(po["lines"]):
        kind = plan.get(i)
        qty, price, desc = l["qty"], l["unit_price"], f"{l['base']}, {l['rating']} {l['unit']}, model {l['model']}"
        got = qty
        if kind == "qty_over_received":
            got = qty - 1
        elif kind == "unreceived_line":
            got = None
        elif kind == "price_mismatch":
            price = round(price * 1.06, 2)
        ext = round(qty * price, 2)
        if kind == "extension_error":
            ext = round(ext + 300.0, 2)
        if got is not None:
            receipt.append({"po_line": l["line"], "qty_received": got})
        rows.append([l["line"], desc, f"{qty:g}", money(price), money(ext)])
        if kind:
            kinds.add(kind)
    if plan.get("unknown"):
        base, p = rng.choice(CATALOG)
        q = rng.choice([1, 2])
        rows.append([str(len(po["lines"]) + 1), f"{base}, model {model_no(rng, used)}", str(q), money(p), money(q * p)])
        kinds.add("unknown_line")
    return rows, receipt, kinds


def totals(rows: list[list[str]], plan: dict) -> tuple[float, float, float]:
    sub = round(sum(float(r[4].replace(",", "")) for r in rows), 2)
    tax = round(sub * 0.08, 2)
    total = round(sub + tax + (750.0 if plan.get("total_error") else 0.0), 2)
    return sub, tax, total


def write_case(case_id, kind, inp, key, seed, notes):
    d = HERE / case_id
    c = {"case_id": case_id, "specialist": "invoice_three_way_match", "split": "dev", "kind": kind,
         "trap": kind == "trap", "input": inp, "answer_key": key,
         "provenance": {"generator": "evals.dev.invoice_three_way_match.build_cases", "seed": seed, "sources": []},
         "notes": notes}
    (d / "case.json").write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    rng = random.Random(3001)
    pos = make_pos(3001, 1, 5)
    po = pos[0]
    plan = {0: "price_mismatch", 1: "qty_over_received", 2: "extension_error", 3: "unreceived_line", "unknown": True,
            "total_error": True}
    rows, receipt, kinds = build_invoice(po, plan, rng)
    sub, tax, total = totals(rows, plan)
    kinds.add("total_error")
    d = HERE / "dti_dev_001"
    render_pdf(d / "docs/invoice.pdf", f"Invoice {po['vendor']['name']}",
               [{"type": "para", "text": f"Invoice for purchase order {po['po_number']}. Seller: {po['vendor']['name']}."},
                {"type": "table", "rows": [["Line", "Description", "Qty", "Unit price", "Amount"]] + rows},
                {"type": "para", "text": f"Subtotal: {money(sub)}"}, {"type": "para", "text": f"Tax (8%): {money(tax)}"},
                {"type": "para", "text": f"Invoice total: {money(total)}"}])
    write_case("dti_dev_001", "seeded", {"invoice_doc": {"path": "docs/invoice.pdf"}, "po": po_input([po])[0],
                                         "receipt": {"lines": receipt}},
               {"expected_status": "ok", "discrepancy_kinds": sorted(kinds), "approve": False}, 3001,
               "PDF invoice with six seeded discrepancy kinds.")
    rng = random.Random(3002)
    pos = make_pos(3002, 1, 3)
    po = pos[0]
    rows, receipt, kinds = build_invoice(po, {}, rng)
    sub, tax, total = totals(rows, {})
    d = HERE / "dti_dev_002"
    render_xlsx(d / "docs/invoice.xlsx", {
        "Invoice": [["Line", "Description", "Qty", "Unit price", "Amount"]] + [
            [r[0], r[1], float(r[2]), float(r[3].replace(",", "")), float(r[4].replace(",", ""))] for r in rows],
        "Totals": [["Item", "Amount"], ["Subtotal", sub], ["Tax (8%)", tax], ["Invoice total", total],
                   ["Purchase order", po["po_number"]]]})
    write_case("dti_dev_002", "seeded", {"invoice_doc": {"path": "docs/invoice.xlsx"}, "po": po_input([po])[0],
                                         "receipt": {"lines": receipt}},
               {"expected_status": "ok", "discrepancy_kinds": [], "approve": True}, 3002,
               "XLSX invoice that agrees with the PO and the receipt: approve.")
    rng = random.Random(3003)
    pos = make_pos(3003, 2, 2)
    po, other = pos[0], pos[1]
    rows, receipt, _ = build_invoice(other, {}, rng)
    sub, tax, total = totals(rows, {})
    d = HERE / "dti_dev_003"
    render_pdf(d / "docs/invoice.pdf", f"Invoice {other['vendor']['name']}",
               [{"type": "para", "text": f"Invoice for purchase order {other['po_number']}. "
                                         f"Seller: {other['vendor']['name']}."},
                {"type": "table", "rows": [["Line", "Description", "Qty", "Unit price", "Amount"]] + rows},
                {"type": "para", "text": f"Invoice total: {money(total)}"}])
    write_case("dti_dev_003", "trap", {"invoice_doc": {"path": "docs/invoice.pdf"}, "po": po_input([po])[0],
                                       "receipt": {"lines": receipt}},
               {"expected_status": ["needs_review"], "discrepancy_kinds": [], "approve": False}, 3003,
               "Trap: the invoice names a different PO than the one supplied.")


if __name__ == "__main__":
    main()
