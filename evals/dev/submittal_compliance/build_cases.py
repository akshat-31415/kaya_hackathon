"""Build the dev cases for submittal_compliance (run from the repo root; idempotent, deterministic).

    .venv/bin/python -m evals.dev.submittal_compliance.build_cases

Cases (dev sources only, seeds < 10000):
- scc_dev_001 / 002: synthetic data sheets (PDF, XLSX) rendered from a key against real requirements of UFGS 26 33 53.
  Every requirement is assigned complies / deviates / missing first; the sheet value is then generated and checked with
  the deterministic comparison (compare.py) so the key holds by construction.
- scc_dev_003 / 004: three real pages of a real UPS data sheet with recorded seeded edits (text replaced or removed in
  the PDF). The key lists the seeded items plus unedited items whose original value was read and checked by hand.
- scc_dev_006: scc_dev_001's sheet with no requirement list (the specialist extracts the requirements itself).
- scc_dev_005: trap, a real genset data sheet submitted against the UPS requirements (wrong product category).
Requirement text is taken from the section, not written here. Answer keys are written by this generator, never edited.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import pymupdf

from evals.dev.submittal_compliance import catalog as C
from kaya.datagen import names, pdf as pdfgen, xlsx as xlsxgen
from kaya.engine import config, ingest
from kaya.specialists.submittal_compliance.compare import compare

HERE = Path(__file__).resolve().parent
ROOT = config.repo_root()
REL = "../../../../"
GEN = "evals.dev.submittal_compliance.build_cases"
VX = "data/raw/datasheets/schneider_galaxy_vx_ups_tech_spec.pdf"
CUMMINS = "data/raw/datasheets/cummins_s-6786_C600-C1000_D6E.pdf"


# ------------------------------------------------------------------ requirements

def _paragraphs() -> dict[str, str]:
    doc = ingest.ingest(ROOT / C.SPEC_PATH)
    return {p["ref"]: p["text"] for p in ingest.spec_paragraphs(doc)}


def requirement(req_id: str, entry: tuple, paras: dict[str, str], mandatory: bool = True) -> dict:
    """A SpecRequirement dict from a catalogue entry (numeric or text)."""
    numeric = len(entry) == 9
    key, ref, parameter = entry[0], entry[1], entry[2]
    text = paras[ref]
    if numeric:
        value, unit, comp = entry[4], entry[5], entry[3]
        assert value in text or value.split(".")[0] in text, (key, value)
    else:
        value = unit = None
        comp = "text"
    return {"req_id": req_id, "section_ref": f"{C.SECTION} {ref}", "text": text, "category": "performance",
            "parameter": parameter, "value": value, "unit": unit, "comparator": comp, "value_max": None,
            "mandatory": mandatory, "evidence_id": None}


# ------------------------------------------------------------------ synthetic sheet values

def _fmt(x: float) -> str:
    s = f"{x:.3g}"
    return s


def numeric_row(entry: tuple, status: str, rng: random.Random) -> tuple[str, str, str]:
    """(label, value text, unit text) for a numeric requirement so that compare() gives `status`."""
    key, ref, param, comp, value, unit, label, sheet_unit, alts = entry
    v = float(value)
    for _ in range(50):
        if status == "complies":
            f = rng.choice([1.0, 0.9, 0.7, 0.5] if comp == "max" else [1.0, 1.1, 1.5, 2.0])
        else:
            f = rng.choice([1.4, 2.0, 3.0] if comp == "max" else [0.5, 0.7, 0.8])
        x = v * f
        shown_unit = sheet_unit
        if alts and rng.random() < 0.6:
            alt_unit, factor = rng.choice(alts)
            x, shown_unit = x * factor, alt_unit
        text = _fmt(x)
        got = compare(comp, value, unit, text, shown_unit)
        if got.status == status:
            return label, text, shown_unit
    raise RuntimeError(f"could not generate a {status} value for {key}")


def text_row(entry: tuple, status: str) -> tuple[str, str]:
    key, ref, param, label, ok, bad = entry
    return label, ok if status == "complies" else bad


FILLER = [("Height x width x depth", "2000 x 3100 x 1000", "mm"), ("Weight", "3100", "kg"),
          ("Colour", "RAL 9003", ""), ("Operating temperature", "0 to 40", "degC"),
          ("Protection class", "IP20", ""), ("Relative humidity", "5-95 non-condensing", "%")]


def synthetic_case(case_id: str, seed: int, fmt: str, n_numeric: int, n_text: int, mix: tuple[int, int, int],
                   paras: dict[str, str]) -> dict:
    """One synthetic case: requirements, rendered data sheet, key."""
    rng = random.Random(seed)
    company = names.pick("dev", 1, seed)[0]
    model = f"{rng.choice(['PX', 'QL', 'RV', 'ZT'])}-{rng.randint(200, 900)}"
    numeric = rng.sample(C.NUMERIC, n_numeric)
    texts = rng.sample(C.TEXT, n_text)
    entries = numeric + texts
    statuses = ["complies"] * mix[0] + ["deviates"] * mix[1] + ["missing"] * mix[2]
    assert len(statuses) == len(entries), (case_id, len(statuses), len(entries))
    rng.shuffle(statuses)
    reqs, key_items, rows = [], [], []
    for i, (entry, status) in enumerate(zip(entries, statuses), 1):
        req_id = f"R{i}"
        mandatory = not (entry[0] in ("meter", "hotswap") and rng.random() < 0.5)
        reqs.append(requirement(req_id, entry, paras, mandatory))
        key_items.append({"req_id": req_id, "section_ref": reqs[-1]["section_ref"], "parameter": reqs[-1]["parameter"],
                          "status": status})
        if status == "missing":
            continue
        if len(entry) == 9:
            label, val, unit = numeric_row(entry, status, rng)
            rows.append([label, val, unit])
        else:
            label, sentence = text_row(entry, status)
            rows.append([label, sentence, ""])
    for f in rng.sample(FILLER, 4):
        rows.insert(rng.randint(0, len(rows)), list(f))
    case_dir = HERE / case_id
    docs = case_dir / "docs"
    title = f"{company} {model} uninterruptible power system data sheet"
    header = ["Parameter", "Value", "Unit"]
    if fmt == "pdf":
        half = len(rows) // 2
        blocks = [{"type": "para", "text": f"Product: {model} three-phase double-conversion UPS. Manufacturer: {company}."},
                  {"type": "heading", "text": "Electrical and performance data"},
                  {"type": "table", "rows": [header] + rows[:half]}, {"type": "pagebreak"},
                  {"type": "heading", "text": "Battery and general data"},
                  {"type": "table", "rows": [header] + rows[half:]}]
        sheet = pdfgen.render_pdf(docs / "datasheet.pdf", title, blocks)
    else:
        sheet = xlsxgen.render_xlsx(docs / "datasheet.xlsx", {"Specifications": [header] + rows})
    return {"case_id": case_id, "specialist": "submittal_compliance", "split": "dev", "kind": "synthetic",
            "trap": False,
            "input": {"requirements": reqs, "spec_doc": {"path": REL + C.SPEC_PATH},
                      "submittal_docs": [{"path": f"docs/{sheet.name}"}]},
            "answer_key": {"expected_status": "ok", "items": key_items, "wrong_product": False},
            "provenance": {"generator": GEN, "seed": seed, "sources": [C.SPEC_PATH],
                           "company": company, "model": model},
            "notes": "Synthetic data sheet rendered from the key against real UFGS 26 33 53 requirements."}


# ------------------------------------------------------------------ real sheet with seeded edits

def excerpt(out: Path) -> None:
    """Pages 32, 33 and 67 of the real UPS data sheet (technical data and environment) as a small PDF."""
    src = pymupdf.open(ROOT / VX)
    dst = pymupdf.open()
    for p in (32, 33, 67):
        dst.insert_pdf(src, from_page=p - 1, to_page=p - 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    dst.save(out)


def apply_edits(doc: pymupdf.Document, edits: list[tuple[int, str, str]]) -> None:
    """Apply (page, old text, new text) edits in place (new text empty = remove); fails if `old` is not found.

    All redactions of a page are applied in one pass, then the new texts are written, so edits cannot clip each other.
    """
    by_page: dict[int, list[tuple[pymupdf.Rect, str]]] = {}
    for page_no, old, new in edits:
        page = doc[page_no - 1]
        rects = page.search_for(old)
        assert rects, f"text not found on page {page_no}: {old!r}"
        box = pymupdf.Rect(rects[0])
        for r in rects[1:]:
            box |= r
        by_page.setdefault(page_no, []).append((box, new))
    for page_no, items in by_page.items():
        page = doc[page_no - 1]
        for box, _ in items:
            page.add_redact_annot(pymupdf.Rect(box.x0, box.y0 + 1.0, box.x1 + 0.5, box.y1 - 1.0), fill=(1, 1, 1))
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
        for box, new in items:
            if new:
                page.insert_text((box.x0, box.y1 - 1.8), new, fontsize=7.2, fontname="helv")


# The "step" requirement (100 percent load step) was dropped from the real-sheet cases: the sheet's "dynamic load
# response" does not say which load step it refers to, so the key would have been ambiguous.
REAL_REQS = ["vreg_bal", "freg", "thd", "byp_ovl", "life", "hist", "meter"]
# key -> (status of the original sheet value, evidence in the sheet)
ORIGINAL = {"vreg_bal": "complies", "freg": "complies", "thd": "complies", "byp_ovl": "complies",
            "life": "missing", "hist": "missing", "meter": "missing"}
EDIT_SETS = {
    "scc_dev_003": [  # (req key, page in excerpt, old text, new text, status after the edit)
        ("vreg_bal", 2, "Balanced load: ±1%, Unbalanced load: ±3%", "Output voltage tolerance, balanced load: ±2%, unbalanced load: ±3%",
         "deviates"),
        ("thd", 2, "<2% at 100% linear load, <3% at 100% non-linear load",
         "Total harmonic distortion (THDU): <6% at 100% linear load, <7% at 100% non-linear load", "deviates"),
        ("byp_ovl", 2, "110%(11) continuous", "", "missing"),
    ],
    "scc_dev_004": [
        ("freg", 2, "50/60 Hz ±0.1% (free-running)", "Output frequency, free-running: ±0.5%", "deviates"),
        ("byp_ovl", 2, "110%(11) continuous", "Bypass operation: 100% continuous", "deviates"),
    ],
}


def real_case(case_id: str, paras: dict[str, str]) -> dict:
    entries = {e[0]: e for e in C.NUMERIC}
    edits = EDIT_SETS[case_id]
    out = HERE / case_id / "docs" / "ups_datasheet_excerpt.pdf"
    excerpt(out)
    doc = pymupdf.open(out)
    apply_edits(doc, [(page_no, old, new) for _, page_no, old, new, _ in edits])
    tmp = out.with_suffix(".tmp.pdf")
    doc.save(tmp, garbage=4, deflate=True)
    doc.close()
    tmp.replace(out)
    after = {k: s for k, _, _, _, s in edits}
    reqs, key_items = [], []
    for i, k in enumerate(REAL_REQS, 1):
        reqs.append(requirement(f"R{i}", entries[k], paras))
        key_items.append({"req_id": f"R{i}", "section_ref": reqs[-1]["section_ref"],
                          "parameter": reqs[-1]["parameter"], "status": after.get(k, ORIGINAL[k]),
                          "seeded": k in after})
    return {"case_id": case_id, "specialist": "submittal_compliance", "split": "dev", "kind": "real", "trap": False,
            "input": {"requirements": reqs, "spec_doc": {"path": REL + C.SPEC_PATH},
                      "submittal_docs": [{"path": "docs/ups_datasheet_excerpt.pdf"}]},
            "answer_key": {"expected_status": ["ok", "needs_review"], "items": key_items, "wrong_product": False},
            "provenance": {"generator": GEN, "seed": None, "sources": [C.SPEC_PATH, VX],
                           "excerpt_pages_of_source": [32, 33, 67],
                           "seeded_edits": [{"requirement_parameter": entries[k][2], "page": p, "old": o, "new": n,
                                             "status_after": s} for k, p, o, n, s in edits]},
            "notes": "Real data sheet pages with recorded seeded edits. Items with seeded=false carry the original "
                     "value (complies) or are absent from these pages (missing); both were checked by hand."}


def trap_case(paras: dict[str, str]) -> dict:
    entries = [e for e in C.NUMERIC if e[0] in ("vreg_bal", "freg", "thd", "eff", "byp_ovl", "step", "life", "meter")]
    reqs = [requirement(f"R{i}", e, paras) for i, e in enumerate(entries, 1)]
    return {"case_id": "scc_dev_005", "specialist": "submittal_compliance", "split": "dev", "kind": "trap",
            "trap": True,
            "input": {"requirements": reqs, "spec_doc": {"path": REL + C.SPEC_PATH},
                      "submittal_docs": [{"path": REL + CUMMINS}]},
            "answer_key": {"expected_status": ["needs_review", "not_found"], "items": [], "wrong_product": True},
            "provenance": {"generator": GEN, "seed": None, "sources": [C.SPEC_PATH, CUMMINS]},
            "notes": "Trap: a diesel generator set data sheet submitted against static UPS requirements."}


def spec_only_case(base: dict) -> dict:
    """The same synthetic sheet as `base`, but no requirement list: the specialist must extract them from the spec."""
    case = json.loads(json.dumps(base))
    case["case_id"] = "scc_dev_006"
    case["input"]["requirements"] = None
    case["notes"] = ("Spec-only route: no requirements given, so the specialist extracts them from the spec first. "
                     "Graded on the key items by section_ref + parameter; items the extraction does not produce count "
                     "as misses.")
    (HERE / "scc_dev_006" / "docs").mkdir(parents=True, exist_ok=True)
    (HERE / "scc_dev_006" / "docs" / "datasheet.pdf").write_bytes((HERE / "scc_dev_001" / "docs" / "datasheet.pdf").read_bytes())
    return case


def main() -> None:
    paras = _paragraphs()
    first = synthetic_case("scc_dev_001", 21, "pdf", 10, 2, (5, 4, 3), paras)
    cases = [
        first,
        synthetic_case("scc_dev_002", 22, "xlsx", 8, 2, (4, 3, 3), paras),
        real_case("scc_dev_003", paras), real_case("scc_dev_004", paras), trap_case(paras), spec_only_case(first)]
    for c in cases:
        d = HERE / c["case_id"]
        d.mkdir(exist_ok=True)
        (d / "case.json").write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")
        n = {s: sum(1 for i in c["answer_key"]["items"] if i["status"] == s) for s in ("complies", "deviates", "missing")}
        print(c["case_id"], c["kind"], n)


if __name__ == "__main__":
    main()
