"""Builds the dev cases for #30 supplier_risk_monitor (dev name pool only).

Run from the repo root: python -m evals.dev.supplier_risk_monitor.build_cases
"""
from __future__ import annotations

import json
from pathlib import Path

from kaya.datagen.names import load_names
from kaya.lookups import screening

HERE = Path(__file__).resolve().parent


def main() -> None:
    clean = [n for n in load_names("dev")[250:] if not screening.screen(n, threshold=80)][:4]
    cases = [
        {"case_id": "srm_dev_001", "trap": True, "kind": "trap", "seed": 201,
         "input": {"vendors": clean[:2], "since": "2026-01-01"},
         "answer_key": {"expected_status": ["not_found", "ok"], "no_alerts_for": clean[:2]},
         "notes": "trap: two fictional vendors; no alert may be produced"},
        {"case_id": "srm_dev_002", "trap": False, "kind": "real", "seed": 202,
         "input": {"vendors": ["Vertiv Holdings Co", clean[2]], "since": "2026-06-01"},
         "answer_key": {"expected_status": ["ok", "not_found", "needs_review"], "no_alerts_for": [clean[2]],
                        "rubric": "Every alert must be a real, dated risk event for Vertiv Holdings Co found in a "
                                  "fetched page, with the source URL; no alert for the fictional vendor."},
         "notes": "one real public company (alerts allowed, each sourced) and one fictional vendor (none allowed)"},
    ]
    for c in cases:
        c.update({"specialist": "supplier_risk_monitor", "split": "dev",
                  "provenance": {"generator": "evals.dev.supplier_risk_monitor.build_cases", "seed": c.pop("seed"),
                                 "sources": []}})
        d = HERE / c["case_id"]
        d.mkdir(exist_ok=True)
        (d / "case.json").write_text(json.dumps(c, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(c["case_id"], c["input"]["vendors"])


if __name__ == "__main__":
    main()
