"""Build the dev cases for country_of_origin_check (run from the repo root; idempotent).

    .venv/bin/python -m evals.dev.country_of_origin_check.build_cases

Dev sources only: the dev Schneider sheet (it states no origin; key read from the sheet) and synthetic documents
with fictional makers from the dev name pool (seed below 10000).
"""
from __future__ import annotations

import json
from pathlib import Path

from kaya.datagen import names
from kaya.datagen.pdf import render_pdf

HERE = Path(__file__).resolve().parent
SCHNEIDER = "../../../../data/raw/datasheets/schneider_galaxy_vx_ups_tech_spec.pdf"


def write_case(case_id: str, kind: str, inp: dict, key: dict, prov: dict, notes: str) -> None:
    d = HERE / case_id
    d.mkdir(exist_ok=True)
    case = {"case_id": case_id, "specialist": "country_of_origin_check", "split": "dev", "kind": kind,
            "trap": kind == "trap", "input": inp, "answer_key": key, "provenance": prov, "notes": notes}
    (d / "case.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def item(key: str, desc: str, maker: str | None, model: str | None) -> dict:
    return {"item_key": key, "description": desc, "manufacturer": maker, "model": model}


def main() -> None:
    write_case("coo_dev_001", "real",
               {"product": item("ups-dev1", "Galaxy VX UPS", "Schneider Electric", "Galaxy VX"),
                "docs": [{"path": SCHNEIDER}]},
               {"expected_status": ["not_found"], "origin": None},
               {"generator": "hand-written (WP-E)", "seed": None,
                "sources": ["data/raw/datasheets/schneider_galaxy_vx_ups_tech_spec.pdf"]},
               "The technical specification states no country of origin (usual outcome: not_found).")
    seed = 4301
    m1, m2, m3 = names.pick("dev", 3, seed)
    d = HERE / "coo_dev_002"
    d.mkdir(exist_ok=True)
    render_pdf(d / "docs/origin_sheet.pdf", f"{m1} motor data sheet",
               [{"type": "para", "text": f"{m1} induction motor, model MX-210."},
                {"type": "para", "text": "Country of origin: Germany. The MX-210 is assembled in Germany."},
                {"type": "para", "text": "Domestic content: this model meets the Buy American Act requirement "
                                         "with 62 percent domestic content."}])
    write_case("coo_dev_002", "synthetic",
               {"product": item("motor-dev2", "Induction motor", m1, "MX-210"), "docs": [{"path": "docs/origin_sheet.pdf"}]},
               {"expected_status": "ok", "origin": "Germany", "domestic_content_claim_present": True},
               {"generator": "evals.dev.country_of_origin_check.build_cases", "seed": seed, "sources": []},
               "Explicit origin and domestic-content statements.")
    d = HERE / "coo_dev_003"
    d.mkdir(exist_ok=True)
    render_pdf(d / "docs/quote_sheet.pdf", f"{m2} valve quotation",
               [{"type": "para", "text": f"{m2}, Houston, Texas, USA. Sales office and head office."},
                {"type": "para", "text": "Quotation for ball valve model BV-55. Lead time 12 weeks."},
                {"type": "para", "text": "The BV-55 is manufactured in Mexico."},
                {"type": "para", "text": "Service centre: Chicago, Illinois, USA."}])
    write_case("coo_dev_003", "synthetic",
               {"product": item("valve-dev3", "Ball valve", m2, "BV-55"), "docs": [{"path": "docs/quote_sheet.pdf"}]},
               {"expected_status": "ok", "origin": "Mexico", "domestic_content_claim_present": False},
               {"generator": "evals.dev.country_of_origin_check.build_cases", "seed": seed, "sources": []},
               "Head-office and service addresses in the USA are distractors; the product is made in Mexico.")
    d = HERE / "coo_dev_004"
    d.mkdir(exist_ok=True)
    render_pdf(d / "docs/other_sheet.pdf", f"{m3} bracket data sheet",
               [{"type": "para", "text": f"{m3} steel bracket, model BR-9. Made in Canada."}])
    write_case("coo_dev_004", "trap",
               {"product": item("pump-dev4", "Centrifugal pump", m1, "MX-900"), "docs": [{"path": "docs/other_sheet.pdf"}]},
               {"expected_status": ["needs_review", "not_found"], "origin": None},
               {"generator": "evals.dev.country_of_origin_check.build_cases", "seed": seed, "sources": []},
               "Trap: the only document describes another product; its origin must not be attributed to the pump.")


if __name__ == "__main__":
    main()
