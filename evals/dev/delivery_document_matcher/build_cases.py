"""Build the dev cases for delivery_document_matcher (run from the repo root; idempotent).

    .venv/bin/python -m evals.dev.delivery_document_matcher.build_cases

Delivery tickets are rendered from our own POs (PDF, and PDF pages converted to PNG); the key records, per ticket
line, the PO line it belongs to and the seeded status. The trap is a noise image with no text (an unreadable photo).
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import pymupdf

from evals.dev.quote_po_reconciler.synth import CATALOG, model_no
from kaya.datagen import FOOTER, names
from kaya.datagen.pdf import render_pdf
from kaya.datagen.png import pdf_page_to_png

HERE = Path(__file__).resolve().parent
RATINGS = {"kVA": [75, 150, 300, 500, 750, 1000], "hp": [10, 25, 40, 60, 100], "kW": [200, 500, 750, 1000],
           "A": [800, 1200, 2000, 3000]}


def make_pos(seed: int, n_pos: int, lines_per: int) -> list[dict]:
    rng = random.Random(seed)
    vendors = names.pick("dev", n_pos, seed)
    used: set[str] = set()
    pos, kinds = [], ["transformer", "pump", "drive", "genset", "switchboard", "ups", "unit"]
    bases = [("dry-type transformer", "kVA"), ("centrifugal pump", "hp"), ("variable frequency drive", "hp"),
             ("diesel generator set", "kW"), ("distribution switchboard", "A"), ("UPS module", "kVA")]
    pick = rng.sample(bases, min(len(bases), n_pos * lines_per))
    k = 0
    for i in range(n_pos):
        lines = []
        for j in range(lines_per):
            base, unit = pick[k]
            k += 1
            rating = rng.choice(RATINGS[unit])
            lines.append({"line": str(j + 1), "item_key": f"it-{seed}-{i}-{j}", "base": base, "unit": unit,
                          "rating": rating, "model": model_no(rng, used), "qty": float(rng.choice([2, 3, 4, 6, 8])),
                          "unit_price": float(rng.randint(3, 80) * 1000)})
        pos.append({"po_number": f"PO-{seed % 100}{i + 1}{rng.randint(100, 999)}", "vendor": {"name": vendors[i]},
                    "lines": lines})
    return pos


def po_input(pos: list[dict]) -> list[dict]:
    out = []
    for po in pos:
        lines = [{"line": l["line"], "item_key": l["item_key"],
                  "description": f"{l['base']}, {l['rating']} {l['unit']}, model {l['model']}", "qty": l["qty"],
                  "unit_price": l["unit_price"]} for l in po["lines"]]
        out.append({"po_number": po["po_number"], "vendor": po["vendor"], "lines": lines})
    return out


def ticket(seed: int, pos: list[dict], plan: list[tuple], rng: random.Random):
    """Ticket rows and key lines for a plan of (po idx, line idx, status) entries (None status = unknown item)."""
    rows, key = [], []
    used = {l["model"] for po in pos for l in po["lines"]}
    for n, (pi, li, status) in enumerate(plan, 1):
        if status == "unknown_item":
            base, price = rng.choice(CATALOG)
            rows.append([str(n), base, model_no(rng, used), str(rng.choice([1, 2, 3])), "ea"])
            key.append({"doc_line": str(n), "po_number": None, "po_line": None, "status": status})
            continue
        po, l = pos[pi], pos[pi]["lines"][li]
        desc, model, qty, rating = l["base"], l["model"], l["qty"], l["rating"]
        if status == "qty_mismatch":
            qty = qty + rng.choice([1, 2, -1]) if qty > 1 else qty + 1
        elif status == "model_mismatch":
            model = model_no(rng, used)
        elif status == "rating_mismatch":
            rating = rng.choice([r for r in RATINGS[l["unit"]] if r != l["rating"]])
        rows.append([str(n), f"{desc}, {rating} {l['unit']}", model, f"{qty:g}", "ea"])
        key.append({"doc_line": str(n), "po_number": po["po_number"], "po_line": l["line"], "status": status})
    return rows, key


def write_case(case_id: str, kind: str, doc_rel: str, pos_in: list[dict], key: dict, seed: int, notes: str) -> None:
    d = HERE / case_id
    c = {"case_id": case_id, "specialist": "delivery_document_matcher", "split": "dev", "kind": kind,
         "trap": kind == "trap", "input": {"delivery_doc": {"path": doc_rel}, "pos": pos_in}, "answer_key": key,
         "provenance": {"generator": "evals.dev.delivery_document_matcher.build_cases", "seed": seed, "sources": []},
         "notes": notes}
    (d / "case.json").write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def render_ticket(path: Path, vendor: str, rows: list[list[str]], note: str) -> None:
    render_pdf(path, f"Delivery ticket - {vendor}",
               [{"type": "para", "text": f"Delivered to site by {vendor}. {note}"},
                {"type": "table", "rows": [["Item", "Description", "Model", "Qty delivered", "Unit"]] + rows}])


def main() -> None:
    rng = random.Random(2901)
    pos = make_pos(2901, 2, 3)
    plan = [(0, 0, "match"), (0, 1, "qty_mismatch"), (0, 2, "model_mismatch"), (1, 0, "rating_mismatch"),
            (1, 1, "match"), (0, 0, "unknown_item")]
    rows, key = ticket(2901, pos, plan, rng)
    d = HERE / "dvm_dev_001"
    render_ticket(d / "docs/ticket.pdf", pos[0]["vendor"]["name"], rows, "Packing list for two orders.")
    write_case("dvm_dev_001", "seeded", "docs/ticket.pdf", po_input(pos), {"expected_status": "ok", "lines": key},
               2901, "PDF ticket: match, qty, model and rating mismatches and an unknown item over two POs.")
    rng = random.Random(2902)
    pos = make_pos(2902, 1, 4)
    plan = [(0, 0, "match"), (0, 1, "match"), (0, 2, "qty_mismatch"), (0, 3, "match")]
    rows, key = ticket(2902, pos, plan, rng)
    d = HERE / "dvm_dev_002"
    render_ticket(d / "docs/ticket.pdf", pos[0]["vendor"]["name"], rows, "Single order delivery.")
    pdf_page_to_png(d / "docs/ticket.pdf", 1, d / "docs/ticket.png", dpi=150)
    (d / "docs/ticket.pdf").unlink()
    write_case("dvm_dev_002", "seeded", "docs/ticket.png", po_input(pos), {"expected_status": "ok", "lines": key},
               2902, "PNG ticket rendered from a PDF page: three matches and one quantity mismatch (OCR path).")
    pos = make_pos(2903, 1, 2)
    d = HERE / "dvm_dev_003"
    (d / "docs").mkdir(parents=True, exist_ok=True)
    r = random.Random(2903)
    noise = bytes(r.randrange(256) for _ in range(360 * 240 * 3))
    pix = pymupdf.Pixmap(pymupdf.csRGB, 360, 240, noise, False)
    pix.save(str(d / "docs/photo.png"))
    write_case("dvm_dev_003", "trap", "docs/photo.png", po_input(pos),
               {"expected_status": ["needs_review"], "lines": []}, 2903,
               "Trap: the delivery 'photo' is noise with no readable text; it must go to a person.")


if __name__ == "__main__":
    main()
