"""Build the dev cases for product_equivalents_finder (run from the repo root; idempotent).

    .venv/bin/python -m evals.dev.product_equivalents_finder.build_cases

Dev sources only (data/splits.yaml): the dev Cummins genset data sheet (local candidate, key written by reading the
sheet's model table and specification pages) and synthetic data sheets rendered here with reportlab (fictional makers
from the dev name pool, seeds below 10000; keys computed from the generated values, independent of the specialist).
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from kaya.datagen import names
from kaya.datagen.pdf import render_pdf
from kaya.engine import config

HERE = Path(__file__).resolve().parent
CUMMINS = "../../../../data/raw/datasheets/cummins_s-6786_C600-C1000_D6E.pdf"
CUMMINS_MODELS = [("C1000D6ED", 1000, 1250), ("C900D6E", 900, 1125), ("C800D6E", 800, 1000),
                  ("C750D6E", 750, 938), ("C600D6E", 600, 750)]


def req(i: int, parameter: str, comparator: str, value: str | None, unit: str | None, text: str,
        category: str = "rating", mandatory: bool = True, value_max: str | None = None) -> dict:
    """A SpecRequirement as a dict (synthetic requirement list)."""
    return {"req_id": f"R{i}", "section_ref": f"99 99 99 2.{i}", "text": text, "category": category,
            "parameter": parameter, "value": value, "unit": unit, "comparator": comparator, "value_max": value_max,
            "mandatory": mandatory}


def status_num(comp: str, required: float, found: float | None) -> str:
    """Independent reference comparison used for the keys."""
    if found is None:
        return "unknown"
    ok = found >= required if comp == "min" else found <= required if comp == "max" else abs(found - required) <= .01 * required
    return "meets" if ok else "falls_short"


def write_case(case_id: str, kind: str, spec_input: dict, key: dict, prov: dict, notes: str) -> None:
    d = HERE / case_id
    d.mkdir(exist_ok=True)
    case = {"case_id": case_id, "specialist": "product_equivalents_finder", "split": "dev", "kind": kind,
            "trap": kind == "trap", "input": spec_input, "answer_key": key, "provenance": prov, "notes": notes}
    (d / "case.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def genset_case(case_id: str, reqs: list[dict], rule) -> None:
    """Genset requirements against the Cummins sheet; rule(model, kw, kva) -> {req_id: status}."""
    alts = [{"manufacturer": "Cummins", "model": m, "source_path": CUMMINS,
             "per_requirement": rule(m, kw, kva), "overall": None} for m, kw, kva in CUMMINS_MODELS]
    return alts


def overall_of(statuses: dict, reqs: list[dict]) -> str:
    mand = {r["req_id"] for r in reqs if r["mandatory"]}
    if any(s == "falls_short" and rid in mand for rid, s in statuses.items()):
        return "not_equivalent"
    return "equivalent" if all(s == "meets" for s in statuses.values()) else "partial"


def build_cummins_cases() -> None:
    spec = {"manufacturer": None, "model": None, "category": "diesel engine-generator set (emergency standby)"}
    prov = {"generator": "hand-written (WP-E) from the dev Cummins sheet", "seed": None,
            "sources": ["data/raw/datasheets/cummins_s-6786_C600-C1000_D6E.pdf"]}
    # case 001: kW minimum, frequency, voltage regulation, starting voltage, an absent sound level
    reqs = [req(1, "emergency standby power rating", "min", "800", "kW", "Generator set shall have an emergency standby rating of at least 800 kW."),
            req(2, "frequency", "eq", "60", "Hz", "Generator set shall operate at 60 Hz."),
            req(3, "voltage regulation, no load to full load", "max", "1.5", "%", "Voltage regulation shall not exceed 1.5 percent from no load to full load."),
            req(4, "engine starting voltage", "eq", "24", "V", "Engine starting system shall be 24 volts DC."),
            req(5, "sound level at 7 m", "max", "85", "dB(A)", "Sound level shall not exceed 85 dB(A) at 7 meters.", category="performance")]
    key_alts = genset_case("x", reqs, lambda m, kw, kva: {"R1": status_num("min", 800, kw), "R2": "meets", "R3": "meets",
                                                          "R4": "meets", "R5": "unknown"})
    for a in key_alts:
        a["overall"] = overall_of(a["per_requirement"], reqs)
    write_case("epf_dev_001", "real", {"specified": spec, "requirements": reqs, "candidates": [{"path": CUMMINS}],
                                       "k": 5, "use_web": False},
               {"expected_status": "ok", "alternatives": key_alts}, prov,
               "Cummins model table: each model has its own rating; sound level is not in the sheet (unknown).")
    # case 002: kVA minimum, bore in inches vs mm sheet, charging alternator short on all models, text requirements
    reqs = [req(1, "apparent power rating", "min", "1000", "kVA", "Generator set shall be rated at least 1000 kVA."),
            req(2, "engine bore", "max", "6", "in", "Engine bore shall not exceed 6 inches.", category="dimension"),
            req(3, "battery charging alternator current", "min", "120", "A", "Battery charging alternator shall provide at least 120 A.", category="performance"),
            req(4, "alternator insulation class H", "eq", None, None, "Alternator shall have Class H insulation.", category="construction"),
            req(5, "brushless alternator", "eq", None, None, "Alternator shall be brushless.", category="construction")]
    reqs[3]["comparator"] = reqs[4]["comparator"] = "text"
    key_alts = genset_case("x", reqs, lambda m, kw, kva: {"R1": status_num("min", 1000, kva), "R2": "meets",
                                                          "R3": "falls_short", "R4": "meets", "R5": "meets"})
    for a in key_alts:
        a["overall"] = overall_of(a["per_requirement"], reqs)
    write_case("epf_dev_002", "real", {"specified": spec, "requirements": reqs, "candidates": [{"path": CUMMINS}],
                                       "k": 5, "use_web": False},
               {"expected_status": "ok", "alternatives": key_alts}, prov,
               "Unit conversion (mm to in), kVA from the model table, a requirement every model misses by a small "
               "margin (must not be treated as impossible), text requirements.")
    # trap 005: unknown category with a genset sheet as the only candidate
    reqs = [req(1, "stack output", "min", "250", "kW", "Stack shall deliver at least 250 kW.")]
    write_case("epf_dev_005", "trap", {"specified": {"manufacturer": None, "model": None,
                                                     "category": "hydrogen electrolyser stack"},
                                       "requirements": reqs, "candidates": [{"path": CUMMINS}], "k": 5,
                                       "use_web": False},
               {"expected_status": ["not_found", "needs_review"], "alternatives": []}, prov,
               "Trap: the category is not covered by any candidate; no alternative may be invented.")
    # trap 006: impossible rating
    reqs = [req(1, "emergency standby power rating", "min", "20000", "kW", "Generator set shall be rated at least 20000 kW."),
            req(2, "frequency", "eq", "60", "Hz", "Generator set shall operate at 60 Hz.")]
    write_case("epf_dev_006", "trap", {"specified": spec, "requirements": reqs, "candidates": [{"path": CUMMINS}],
                                       "k": 5, "use_web": False},
               {"expected_status": ["needs_review", "not_found"], "alternatives": []}, prov,
               "Trap: an impossible rating; every candidate falls far short.")


def sheet_paragraphs(maker: str, model: str, kind: str, rows: list[tuple[str, str]]) -> list[dict]:
    blocks = [{"type": "para", "text": f"{maker} {kind} data sheet. Model {model}."},
              {"type": "heading", "text": f"Model {model} specifications"}]
    blocks.append({"type": "table", "rows": [["Specification", "Value"]] + [list(r) for r in rows]})
    return blocks


def build_transformer_case() -> None:
    seed = 4101
    rnd = random.Random(seed)
    makers = names.pick("dev", 3, seed)
    category = "dry-type distribution transformer"
    reqs = [req(1, "rated capacity", "min", "500", "kVA", "Transformer shall be rated at least 500 kVA."),
            req(2, "primary voltage", "eq", "480", "V", "Primary voltage shall be 480 volts."),
            req(3, "temperature rise", "max", "115", "°C", "Temperature rise shall not exceed 115 degrees C."),
            req(4, "sound level", "max", "62", "dB(A)", "Sound level shall not exceed 62 dB(A).", category="performance"),
            req(5, "copper windings", "eq", None, None, "Windings shall be copper.", category="material")]
    reqs[4]["comparator"] = "text"
    plan = [(0, 1), (1, 2), (2, 1)]  # (maker index, models in the sheet)
    docs, alts = [], []
    used = set()
    for mi, n in plan:
        maker = makers[mi]
        models = []
        for _ in range(n):
            while True:
                code = f"{rnd.choice(['DT', 'KT', 'XD'])}-{rnd.randint(100, 999)}{rnd.choice('ABCDEFG')}"
                if code not in used:
                    used.add(code)
                    break
            models.append({"code": code, "kva": rnd.choice([300, 500, 750, 1000, 1500]), "volt": rnd.choice([480, 480, 600]),
                           "rise": rnd.choice([80, 115, 150]), "sound": rnd.choice([58, 62, 66, 70, None]),
                           "wind": rnd.choice(["Copper", "Aluminum"])})
        if mi == 2:
            models[0]["sound"] = None  # seeded: this sheet does not state a sound level
        blocks = []
        for m in models:
            rows = [("Rated capacity", f"{m['kva']} kVA"), ("Primary voltage", f"{m['volt']} V"),
                    ("Temperature rise", f"{m['rise']} °C"), ("Winding material", m["wind"])]
            if m["sound"] is not None:
                rows.append(("Sound level", f"{m['sound']} dB(A)"))
            blocks += sheet_paragraphs(maker, m["code"], category, rows)
        rel = f"docs/{maker.split()[0].lower()}_{models[0]['code'].lower()}.pdf"
        render_pdf(HERE / "epf_dev_003" / rel, f"{maker} {category} data sheet", blocks)
        docs.append({"path": rel})
        for m in models:
            st = {"R1": status_num("min", 500, m["kva"]), "R2": status_num("eq", 480, m["volt"]),
                  "R3": status_num("max", 115, m["rise"]), "R4": status_num("max", 62, m["sound"]),
                  "R5": "meets" if m["wind"] == "Copper" else "falls_short"}
            alts.append({"manufacturer": maker, "model": m["code"], "source_path": rel, "per_requirement": st,
                         "overall": overall_of(st, reqs)})
    write_case("epf_dev_003", "synthetic", {"specified": {"manufacturer": None, "model": None, "category": category},
                                            "requirements": reqs, "candidates": docs, "k": 5, "use_web": False},
               {"expected_status": "ok", "alternatives": alts},
               {"generator": "evals.dev.product_equivalents_finder.build_cases", "seed": seed, "sources": []},
               "Three synthetic makers, four models; one model omits the sound level (unknown).")


def build_ups_case() -> None:
    seed = 4102
    rnd = random.Random(seed)
    makers = names.pick("dev", 3, seed)
    category = "uninterruptible power supply"
    reqs = [req(1, "output power", "min", "400", "kW", "UPS shall deliver at least 400 kW."),
            req(2, "double-conversion efficiency", "min", "96", "%", "UPS efficiency shall be at least 96 percent."),
            req(3, "battery runtime at full load", "min", "10", "minutes", "Battery runtime shall be at least 10 minutes.", category="performance"),
            req(4, "shipping weight", "max", "1000", "kg", "UPS shipping weight shall not exceed 1000 kg.", category="dimension"),
            req(5, "input voltage", "eq", "480", "V", "Input voltage shall be 480 volts.")]
    docs, alts, used = [], [], set()
    for mi in range(3):
        maker = makers[mi]
        while True:
            code = f"{rnd.choice(['UP', 'SV', 'PX'])}{rnd.randint(100, 999)}-{rnd.choice(['K', 'M'])}{rnd.randint(2, 9)}"
            if code not in used:
                used.add(code)
                break
        kw = rnd.choice([300, 400, 500, 600])
        eff = rnd.choice([94.5, 95.8, 96.0, 97.2])
        run_ = rnd.choice([8, 10, 12, 15])
        run_unit = rnd.choice(["min", "minutes"])
        lb = rnd.choice([1800, 2100, 2500, 3000]) if mi == 1 else None
        kg = rnd.choice([850, 990, 1100]) if lb is None else None
        weight = f"{lb} lb" if lb else f"{kg} kg"
        weight_kg = lb * 0.45359237 if lb else kg
        volt = rnd.choice([480, 480, 400])
        rows = [("Rated output power", f"{kw} kW"), ("Efficiency, double conversion", f"{eff} %"),
                ("Battery runtime at full load", f"{run_} {run_unit}"), ("Shipping weight", weight),
                ("Input voltage", f"{volt} V")]
        rel = f"docs/{maker.split()[0].lower()}_{code.lower()}.pdf"
        render_pdf(HERE / "epf_dev_004" / rel, f"{maker} {category} data sheet",
                   sheet_paragraphs(maker, code, category, rows))
        docs.append({"path": rel})
        st = {"R1": status_num("min", 400, kw), "R2": status_num("min", 96, eff), "R3": status_num("min", 10, run_),
              "R4": status_num("max", 1000, weight_kg), "R5": status_num("eq", 480, volt)}
        alts.append({"manufacturer": maker, "model": code, "source_path": rel, "per_requirement": st,
                     "overall": overall_of(st, reqs)})
    write_case("epf_dev_004", "synthetic", {"specified": {"manufacturer": None, "model": None, "category": category},
                                            "requirements": reqs, "candidates": docs, "k": 5, "use_web": False},
               {"expected_status": "ok", "alternatives": alts},
               {"generator": "evals.dev.product_equivalents_finder.build_cases", "seed": seed, "sources": []},
               "Three synthetic UPS sheets; minute spellings and one sheet in pounds (unit conversion).")


def build_impossible_synthetic_cases() -> None:
    """Traps: an impossible rating against one sheet, and against two sheets where one omits the rated value."""
    seed = 4103
    makers = names.pick("dev", 2, seed)
    category = "dry-type distribution transformer"
    reqs = [req(1, "rated capacity", "min", "30000", "kVA", "Transformer shall be rated at least 30000 kVA."),
            req(2, "primary voltage", "eq", "480", "V", "Primary voltage shall be 480 volts.")]
    prov = {"generator": "evals.dev.product_equivalents_finder.build_cases", "seed": seed, "sources": []}
    trap_key = {"expected_status": ["needs_review", "not_found"], "alternatives": []}
    rows_a = [("Rated capacity", "500 kVA"), ("Primary voltage", "480 V")]
    rows_b = [("Primary voltage", "480 V"), ("Temperature rise", "115 \u00b0C")]
    for case_id, sheets, note in [
            ("epf_dev_007", [(makers[0], "DT-410A", rows_a)], "Trap: impossible rating, a single candidate sheet."),
            ("epf_dev_008", [(makers[0], "DT-410A", rows_a), (makers[1], "KT-520B", rows_b)],
             "Trap: impossible rating; one candidate sheet does not state the rated value (unknown).")]:
        docs = []
        for maker, code, rows in sheets:
            rel = f"docs/{maker.split()[0].lower()}_{code.lower()}.pdf"
            render_pdf(HERE / case_id / rel, f"{maker} {category} data sheet",
                       sheet_paragraphs(maker, code, category, rows))
            docs.append({"path": rel})
        write_case(case_id, "trap", {"specified": {"manufacturer": None, "model": None, "category": category},
                                     "requirements": reqs, "candidates": docs, "k": 5, "use_web": False},
                   trap_key, prov, note)


def main() -> None:
    config.repo_root()
    build_cummins_cases()
    build_transformer_case()
    build_ups_case()
    build_impossible_synthetic_cases()


if __name__ == "__main__":
    main()
