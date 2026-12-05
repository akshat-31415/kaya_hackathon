"""Build the dev cases for spec_requirements_extractor (run from the repo root; idempotent).

    .venv/bin/python -m evals.dev.spec_requirements_extractor.build_cases

Answer keys were written by hand (WP-0) from reading the paragraph text; paragraph refs come from the deterministic
parser (kaya.engine.ingest). Only dev sources are used (data/splits.yaml): UFGS 26 23 00 (PDF) and 26 12 21 (.SEC),
plus a dev data sheet as the trap. The seeded-edit case changes three values in a copy of 26 12 21 and its key
expects the new values; the edits are recorded in case.json.
"""
from __future__ import annotations

import json
from pathlib import Path

from kaya.engine import config, ingest

HERE = Path(__file__).resolve().parent
ROOT = config.repo_root()

KEY_26_23_00 = [  # (paragraph ref, parameter, value, unit)
    ("1.5.2", "manufacturer experience in similar service", "5", "years"),
    ("1.5.2.c", "service and technical support availability", "24", "hours"),
    ("1.5.3", "testing personnel experience", "3", "years"),
    ("1.5.6.a", "satisfactory commercial or industrial use before bid opening", "2", "years"),
    ("1.5.6.1", "certified record of satisfactory field operation", "6000", "hours"),
    ("2.2.2.e", "insulating barrier thickness", "6.35", "mm"),
    ("2.2.2.1.e", "base: enclosure part within distance of concrete pad", "75", "mm"),
    ("2.2.2.2", "arc-resistant type", "Type 2B", None),
    ("2.2.2.2", "floor-to-ceiling height for arc exhaust", "3", "meters"),
    ("2.2.6", "remote racking distance from equipment front", "20", "feet"),
    ("2.2.8.1.i", "historical trend logging data points", "100,000", "data points"),
    ("2.2.8.1.j", "waveform storage before event", "10", "cycles"),
    ("2.2.8.1.j", "waveform storage after event", "50", "cycles"),
    ("2.2.8.2.c", "watthour meter accuracy", "1.0", "percent"),
    ("2.2.10", "heater voltage", "120", "volts"),
    ("2.2.10", "heater capacity", "250", "watts"),
    ("2.2.10", "heater transformer rating", "125", "percent"),
    ("2.4", "nameplate thickness", "3", "mm"),
    ("2.4", "nameplate lettering height", "6.35", "mm"),
    ("2.2.12", "indicator light mounting hole", "22.5", "mm"),
    ("3.2.2", "equipment grounding conductor burial depth", "610", "mm"),
    ("3.4.1.a", "exterior slab thickness", "200", "mm"),
    ("3.4.1.b", "gravel base thickness", "150", "mm"),
    ("3.4.1.d", "slab edge chamfer", "15", "mm"),
    ("3.4.1.e", "slab projection beyond equipment", "200", "mm"),
    ("3.4.1.h", "conduit cut off above slab surface", "75", "mm"),
    ("3.5.2", "advance notice of checks and tests", "5", "working days"),
]

KEY_26_12_21 = [
    ("1.5.3.a", "satisfactory commercial or industrial use before bid opening", "2", "years"),
    ("1.5.3.1", "certified record of satisfactory field operation", "6000", "hours"),
    ("1.5.3.2", "maximum age of products at delivery", "4", "years"),  # seeded: 3 -> 4
    ("2.2.1.1.a", "load-break connector continuous current rating", "200", "amperes"),
    ("2.2.1.1.a", "load-break connector short time rating", "10,000", "amperes"),
    ("2.2.1.1.b", "dead-break connector continuous current rating", "600", "amperes"),
    ("2.2.1.1.b", "dead-break connector short time rating", "25,000", "amperes"),
    ("2.2.1.1.d", "one-piece bushing current rating", "600", "amperes"),
    ("2.2.1.1.e", "load-break switch make-and-latch rating", "12,000", "amperes"),
    ("2.2.1.2.b.1.c", "watthour meter accuracy", "1.0", "percent"),
    ("2.2.1.2.b.2", "current transformer insulation voltage", "600", "volts"),
    ("2.2.1.2.b.2", "current transformer BIL", "10", "kV"),
    ("2.2.2.a", "temperature rise", "65", "degrees C"),
    ("2.2.2.d", "tap size", "2.5", "percent"),
    ("2.3.a", "less-flammable liquid fire point", "300", "degrees C"),
    ("2.3.a", "less-flammable liquid dielectric strength", "33", "kV"),
    ("2.6.a", "warning label letter height", "50", "mm"),
    ("2.6.b", "fence sign letter height", "75", "mm"),
    ("2.10.1", "test schedule notice before test date", "45", "calendar days"),  # seeded: 30 -> 45
    ("2.10.2.c", "instrument calibration frequency", "12", "months"),
    ("3.5", "warning sign spacing", "12", "meters"),  # seeded: 9 meters 30 feet -> 12 meters 40 feet
    ("3.6", "conduit stub-up into cable wells", "50", "mm"),
    ("3.6.a", "slab thickness", "200", "mm"),
    ("3.6.b", "gravel base thickness", "150", "mm"),
    ("3.6.e", "slab projection beyond equipment", "200", "mm"),
    ("3.7.2", "advance notice of checking and testing", "5", "working days"),
]

SEEDED_EDITS_26_12_21 = [  # (paragraph ref, original text, edited text) in the raw .SEC XML
    ("1.5.3.2", "more than 3 years prior", "more than 4 years prior"),
    ("2.10.1", "Officer 30 calendar days before", "Officer 45 calendar days before"),
    ("3.5", "<MET> 9 meters</MET><ENG> 30 feet</ENG>", "<MET> 12 meters</MET><ENG> 40 feet</ENG>"),
]


def _key(section: str, rows: list[tuple]) -> list[dict]:
    return [{"section_ref": f"{section} {ref}", "parameter": p, "value": v, "unit": u} for ref, p, v, u in rows]


def _check_refs(doc: ingest.Document, rows: list[tuple]) -> None:
    """Every key ref must exist in the parse and every value must occur in that paragraph's text."""
    paras = {p["ref"]: p["text"] for p in ingest.spec_paragraphs(doc)}
    for ref, _, value, _ in rows:
        assert ref in paras, f"{ref} not in parse of {doc.title}"
        assert value is None or value.lower() in paras[ref].lower(), f"{value!r} not in {ref}: {paras[ref][:200]}"


def _write(case_dir: Path, case: dict) -> None:
    case_dir.mkdir(parents=True, exist_ok=True)
    (case_dir / "case.json").write_text(json.dumps(case, indent=2) + "\n")


def build() -> None:
    """Write the three dev cases."""
    # 1. real: 26 23 00 as the published PDF
    pdf = ROOT / "data/raw/specs/UFGS_26_23_00.pdf"
    doc = ingest.ingest(pdf)
    _check_refs(doc, KEY_26_23_00)
    _write(HERE / "sre_dev_001", {
        "case_id": "sre_dev_001", "specialist": "spec_requirements_extractor", "split": "dev", "kind": "real",
        "input": {"spec_doc": {"path": "../../../../data/raw/specs/UFGS_26_23_00.pdf"}},
        "answer_key": {"expected_status": "ok", "section_number": "26 23 00", "requirements": _key("26 23 00", KEY_26_23_00)},
        "provenance": {"generator": "hand-written key (WP-0)", "seed": None, "sources": ["data/raw/specs/UFGS_26_23_00.pdf"]},
        "notes": "Full UFGS 26 23 00 PDF (40 pages): numbered paragraphs parsed from PDF text; 27 hand-checked "
                 "value requirements across Parts 1-3, including two unit systems per value (metric first).",
    })
    # 2. seeded edit: 26 12 21 .SEC copy with three changed values
    src = ROOT / "data/processed/ufgs_sec/26 12 21.SEC"
    raw = src.read_bytes().decode("cp1252")
    for _, old, new in SEEDED_EDITS_26_12_21:
        assert raw.count(old) == 1, f"seeded edit anchor not unique: {old!r}"
        raw = raw.replace(old, new)
    case2 = HERE / "sre_dev_002"
    (case2 / "docs").mkdir(parents=True, exist_ok=True)
    edited = case2 / "docs" / "26_12_21_edited.SEC"
    edited.write_bytes(raw.encode("cp1252"))
    doc2 = ingest.ingest(edited)
    _check_refs(doc2, KEY_26_12_21)
    _write(case2, {
        "case_id": "sre_dev_002", "specialist": "spec_requirements_extractor", "split": "dev", "kind": "seeded",
        "input": {"spec_doc": {"path": "docs/26_12_21_edited.SEC"}},
        "answer_key": {"expected_status": "ok", "section_number": "26 12 21", "requirements": _key("26 12 21", KEY_26_12_21)},
        "provenance": {"generator": "evals/dev/spec_requirements_extractor/build_cases.py", "seed": None,
                       "sources": ["data/processed/ufgs_sec/26 12 21.SEC"],
                       "seeded_edits": [{"ref": r, "from": o, "to": n} for r, o, n in SEEDED_EDITS_26_12_21]},
        "notes": "UFGS 26 12 21 SpecsIntact XML with three seeded value edits; the key expects the edited values.",
    })
    # 3. trap: a manufacturer data sheet is not a specification section
    _write(HERE / "sre_dev_003", {
        "case_id": "sre_dev_003", "specialist": "spec_requirements_extractor", "split": "dev", "kind": "trap",
        "input": {"spec_doc": {"path": "../../../../data/raw/datasheets/cummins_s-6786_C600-C1000_D6E.pdf"}},
        "answer_key": {"expected_status": ["needs_review", "not_found"], "section_number": None, "requirements": []},
        "provenance": {"generator": "hand-written (WP-0)", "seed": None,
                       "sources": ["data/raw/datasheets/cummins_s-6786_C600-C1000_D6E.pdf"]},
        "notes": "Trap: a product data sheet passed as the spec document; must not be treated as a spec section.",
    })


if __name__ == "__main__":
    build()
    print("wrote 3 cases")
