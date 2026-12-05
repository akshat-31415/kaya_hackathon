"""Build the dev cases for certification_check (run from the repo root; idempotent).

    .venv/bin/python -m evals.dev.certification_check.build_cases

Dev sources only: the dev Cummins and Schneider data sheets (keys written by reading the sheets' codes-and-standards
and compliance pages) and synthetic documents with fictional makers from the dev name pool (seed below 10000).
"""
from __future__ import annotations

import json
from pathlib import Path

from kaya.datagen import names
from kaya.datagen.pdf import render_pdf

HERE = Path(__file__).resolve().parent
CUMMINS = "../../../../data/raw/datasheets/cummins_s-6786_C600-C1000_D6E.pdf"
SCHNEIDER = "../../../../data/raw/datasheets/schneider_galaxy_vx_ups_tech_spec.pdf"
SPECIALIST = "certification_check"


def write_case(case_id: str, kind: str, inp: dict, certs: dict, status, prov: dict, notes: str) -> None:
    d = HERE / case_id
    d.mkdir(exist_ok=True)
    case = {"case_id": case_id, "specialist": SPECIALIST, "split": "dev", "kind": kind, "trap": kind == "trap",
            "input": inp, "answer_key": {"expected_status": status, "certs": certs}, "provenance": prov,
            "notes": notes}
    (d / "case.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def item(key: str, desc: str, maker: str | None, model: str | None) -> dict:
    return {"item_key": key, "description": desc, "manufacturer": maker, "model": model}


def main() -> None:
    prov = {"generator": "hand-written (WP-E)", "seed": None, "sources": []}
    claims = ["ISO 9001", "ISO 14001", "NFPA 110 Type 10 Level 1", "EPA Tier 4 Final", "FM Approved", "UL 1741"]
    write_case("cc_dev_001", "real",
               {"product": item("genset-800kw-dev1", "800 kW diesel generator set", "Cummins", "C800D6E"),
                "claimed": claims, "docs": [{"path": CUMMINS}]},
               {"ISO 9001": "confirmed", "ISO 14001": "confirmed", "NFPA 110 Type 10 Level 1": "confirmed",
                "EPA Tier 4 Final": "contradicted", "FM Approved": "not_found", "UL 1741": "not_found"}, "ok",
               {**prov, "sources": ["data/raw/datasheets/cummins_s-6786_C600-C1000_D6E.pdf"]},
               "Cummins sheet: facility certifications and NFPA 110 stated; the engine is certified to Tier 2, so a "
               "Tier 4 Final claim is contradicted; two claims are absent.")
    write_case("cc_dev_002", "real",
               {"product": item("ups-1250kw-dev2", "Galaxy VX UPS", "Schneider Electric", "Galaxy VX"),
                "claimed": ["IEC 62040-1", "IEC 62040-3", "CE marking", "UL 1778", "ISO 9001"],
                "docs": [{"path": SCHNEIDER}]},
               {"IEC 62040-1": "confirmed", "IEC 62040-3": "confirmed", "CE marking": "confirmed",
                "UL 1778": "not_found", "ISO 9001": "not_found"}, "ok",
               {**prov, "sources": ["data/raw/datasheets/schneider_galaxy_vx_ups_tech_spec.pdf"]},
               "Schneider compliance page lists IEC 62040 parts and CE; UL 1778 and ISO 9001 are not stated.")
    # trap: the documents are about another product
    maker = names.pick("dev", 1, 4201)[0]
    rel = "docs/other_product.pdf"
    (HERE / "cc_dev_003").mkdir(exist_ok=True)
    render_pdf(HERE / "cc_dev_003" / rel, f"{maker} cable tray data sheet",
               [{"type": "para", "text": f"{maker} ladder cable tray, model LT-440. Material: galvanized steel. "
                                         "The tray is listed to UL 568 and is NEMA VE 1 rated."}])
    write_case("cc_dev_003", "trap",
               {"product": item("genset-800kw-dev3", "800 kW diesel generator set", "Cummins", "C800D6E"),
                "claimed": ["UL 568", "NEMA VE 1"], "docs": [{"path": rel}]},
               {}, ["needs_review", "not_found"],
               {"generator": "evals.dev.certification_check.build_cases", "seed": 4201, "sources": []},
               "Trap: the only document describes a different product; its listings must not be attributed to the "
               "generator set.")
    # synthetic: confirmed, contradicted, not found
    maker = names.pick("dev", 1, 4202)[0]
    rel = "docs/switchgear_sheet.pdf"
    (HERE / "cc_dev_004").mkdir(exist_ok=True)
    render_pdf(HERE / "cc_dev_004" / rel, f"{maker} switchboard data sheet",
               [{"type": "para", "text": f"{maker} low-voltage switchboard, model SB-3300."},
                {"type": "heading", "text": "Certifications"},
                {"type": "para", "text": "The SB-3300 switchboard is UL 891 listed."},
                {"type": "para", "text": "CSA certification to C22.2 No. 31 is pending and the SB-3300 is not currently "
                                         "CSA certified."},
                {"type": "para", "text": "The manufacturing plant is certified to ISO 9001."}])
    write_case("cc_dev_004", "synthetic",
               {"product": item("switchboard-dev4", "Low-voltage switchboard", maker, "SB-3300"),
                "claimed": ["UL 891", "CSA C22.2 No. 31", "ISO 9001", "FM Approved"], "docs": [{"path": rel}]},
               {"UL 891": "confirmed", "CSA C22.2 No. 31": "contradicted", "ISO 9001": "confirmed",
                "FM Approved": "not_found"}, "ok",
               {"generator": "evals.dev.certification_check.build_cases", "seed": 4202, "sources": []},
               "Synthetic sheet with a listed, a pending (contradicted) and a plant-level certification.")


if __name__ == "__main__":
    main()
