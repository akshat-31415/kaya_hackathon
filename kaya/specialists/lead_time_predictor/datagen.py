"""Dev-case generator for #5 lead_time_predictor (leave-one-source-out cases and traps).

Run from the repo root: `python -m kaya.specialists.lead_time_predictor.datagen`. Published values come from the
reference CSV rows of the excluded source, so the key is computed, not typed. Dev cases only.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from kaya.schemas import make_item_key

ROOT = Path(__file__).resolve().parents[3]
CSV_PATH = ROOT / "data" / "processed" / "lead_time_reference.csv"
OUT = ROOT / "evals" / "dev" / "lead_time_predictor"

# (case id, item description, category hint, family keyword used to find the key row, excluded source needle,
#  row selector on the published value, kind)
SPECS = [
    ("lt_dev_001", "13.8 kV metal-clad switchgear lineup, 3000 A main bus", None, "switchgear",
     "making-the-connection-executive-summary", "survey_average", "real"),
    ("lt_dev_002", "230 kV generator step-up transformer, 150 MVA", "power transformer", "gsu_transformer",
     "powermag.com/transformers-in-2026", "survey_average", "real"),
    ("lt_dev_003", "Substation power transformer, 50 MVA, oil-filled", None, "transformer_average_2024",
     "woodmac.com", "survey_average", "real"),
]


def _rows() -> list[dict]:
    with open(CSV_PATH, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _published(rows: list[dict], cat: str, needle: str) -> tuple[float, str]:
    for r in rows:
        if r["category"] == cat and needle in r["source_url"] and r["mid_weeks"]:
            return float(r["mid_weeks"]), r["source_url"]
    raise SystemExit(f"no row for {cat} / {needle}")


def _case(cid: str, desc: str, cat: str | None, key: dict, kind: str, expected, env: dict | None, notes: str) -> dict:
    case = {
        "case_id": cid, "specialist": "lead_time_predictor", "split": "dev", "kind": kind, "trap": kind == "trap",
        "input": {"item": {"item_key": make_item_key(cat or "item", None, desc), "description": desc},
                  "category": cat, "region": "US", "order_date": "2026-12-05"},
        "answer_key": {**key, "expected_status": expected},
        "provenance": {"generator": "kaya.specialists.lead_time_predictor.datagen", "seed": None,
                       "sources": ["data/processed/lead_time_reference.csv"]},
        "notes": notes,
    }
    if env:
        case["eval_env"] = env
    return case


def main() -> None:
    rows = _rows()
    cases = []
    for cid, desc, cat, rowcat, needle, _sel, kind in SPECS:
        val, url = _published(rows, rowcat, needle)
        cases.append(_case(cid, desc, cat, {"category": rowcat.split("_average")[0], "published_value_weeks": val,
                                           "excluded_source_url": url}, kind, "ok",
                           {"KAYA_LEADTIME_EXCLUDE_URLS": url},
                           "Leave one source out: the excluded source's published value must fall inside P10-P90."))
    gen_url = next(r["source_url"] for r in rows if r["category"] == "generator")
    cases.append(_case("lt_dev_004", "Quantum busbar, 4000 A, room-temperature superconducting", None,
                       {"category": None, "published_value_weeks": None, "excluded_source_url": None}, "trap",
                       ["needs_review", "not_found"], None, "Made-up item type: no reference rows, must not guess."))
    cases.append(_case("lt_dev_005", "Standby diesel generator set, 2 MW", "generator",
                       {"category": "generator", "published_value_weeks": None, "excluded_source_url": gen_url},
                       "trap", ["needs_review"], {"KAYA_LEADTIME_EXCLUDE_URLS": gen_url},
                       "Only one reference row left after the exclusion: fewer than 2 rows means needs_review."))
    for c in cases:
        d = OUT / c["case_id"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "case.json").write_text(json.dumps(c, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(cases)} cases to {OUT}")


if __name__ == "__main__":
    main()
