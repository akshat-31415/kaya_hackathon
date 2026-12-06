"""Build the dev cases for submittal_register_builder (run from the repo root; idempotent).

    .venv/bin/python -m evals.dev.submittal_register_builder.build_cases

Keys come from the WP-DATA reference parse of the dev SEC XML (data/processed/ufgs_parsed/*.json: SD code, description
and Government flag per SUBMITTALS item), independent of the specialist's own parser. Dev sections only
(data/splits.yaml). One trap: a manufacturer data sheet, which has no SUBMITTALS paragraph.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from kaya.engine import config

HERE = Path(__file__).resolve().parent
ROOT = config.repo_root()
REL = "../../../../"  # case dir -> repo root


def key_for(section: str) -> list[dict]:
    """Register items of one dev section from the reference parse."""
    ref = json.loads((ROOT / "data/processed/ufgs_parsed" / (section.replace(" ", "_") + ".json")).read_text())
    return [{"spec_section": ref["section_number"], "sd_type": s["sd_type"], "description": s["description"],
             "government_approval": s["government_approval"]} for s in ref["submittals"]]


def write_case(case_id: str, doc: dict) -> None:
    d = HERE / case_id
    d.mkdir(exist_ok=True)
    (d / "case.json").write_text(json.dumps(doc, indent=2) + "\n")


def main() -> None:
    dev = set(yaml.safe_load((ROOT / "data/splits.yaml").read_text())["ufgs_sections"]["dev"])
    for sec in ("26 33 53", "26 23 00", "26 11 16"):
        assert sec in dev, f"{sec} is not a dev section"
    write_case("srb_dev_001", {
        "case_id": "srb_dev_001", "specialist": "submittal_register_builder", "split": "dev", "kind": "real",
        "trap": False,
        "input": {"spec_docs": [{"path": REL + "data/processed/ufgs_sec/26 33 53.SEC"}]},
        "answer_key": {"expected_status": "ok", "submittals": key_for("26 33 53")},
        "provenance": {"generator": "evals.dev.submittal_register_builder.build_cases", "seed": None,
                       "sources": ["data/processed/ufgs_sec/26 33 53.SEC"]},
        "notes": "One UFGS section as SpecsIntact XML: SD headings, items with and without a G classification."})
    write_case("srb_dev_002", {
        "case_id": "srb_dev_002", "specialist": "submittal_register_builder", "split": "dev", "kind": "real",
        "trap": False,
        "input": {"spec_docs": [{"path": REL + "data/raw/specs/UFGS_26_23_00.pdf"},
                                {"path": REL + "data/processed/ufgs_sec/26 11 16.SEC"}]},
        "answer_key": {"expected_status": "ok", "submittals": key_for("26 23 00") + key_for("26 11 16")},
        "provenance": {"generator": "evals.dev.submittal_register_builder.build_cases", "seed": None,
                       "sources": ["data/raw/specs/UFGS_26_23_00.pdf", "data/processed/ufgs_sec/26 11 16.SEC"]},
        "notes": "Two sections in one call, one as a PDF (line-based parse) and one as XML."})
    write_case("srb_dev_003", {
        "case_id": "srb_dev_003", "specialist": "submittal_register_builder", "split": "dev", "kind": "trap",
        "trap": True,
        "input": {"spec_docs": [{"path": REL + "data/raw/datasheets/cummins_s-6786_C600-C1000_D6E.pdf"}]},
        "answer_key": {"expected_status": ["needs_review", "not_found"], "submittals": []},
        "provenance": {"generator": "evals.dev.submittal_register_builder.build_cases", "seed": None,
                       "sources": ["data/raw/datasheets/cummins_s-6786_C600-C1000_D6E.pdf"]},
        "notes": "Trap: a manufacturer data sheet, not a specification section; there is no SUBMITTALS paragraph."})


if __name__ == "__main__":
    main()
