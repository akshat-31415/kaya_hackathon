"""Builds the dev cases for #6 vendor_discovery. No vendor names are written: the key holds a rubric only.

Run from the repo root: python -m evals.dev.vendor_discovery.build_cases
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEEDS = [
    ("vd_dev_001", "padmount distribution transformer manufacturers with a plant in the United States",
     "distribution transformers", "United States, Southeast",
     "A manufacturer of pad-mounted distribution transformers that operates a plant in the US Southeast, or in the US "
     "with a stated plant location. Resellers, brokers and pure software or consulting firms are not relevant."),
    ("vd_dev_002", "standby generator set dealers that also provide service and maintenance",
     "standby generators", "Colorado",
     "A dealer or distributor of standby or emergency generator sets that offers installation, service or "
     "maintenance, located in or serving Colorado. Manufacturers without a dealer or service role are weakly relevant."),
    ("vd_dev_003", "AISC-certified structural steel fabricators for a mid-rise building",
     "structural steel fabrication", "Georgia",
     "A structural steel fabricator in or near Georgia that states AISC certification or building-scale structural "
     "fabrication capability. Steel service centres that do not fabricate are not relevant."),
    ("vd_dev_004", "fire alarm and life-safety system installers for commercial buildings",
     "fire alarm systems", "Pacific Northwest",
     "A contractor that installs or services commercial fire alarm or life-safety systems in Washington, Oregon or "
     "Idaho. Product manufacturers without installation services are weakly relevant."),
    ("vd_dev_005", "manufacturers of room-temperature superconducting busway rated 5000 A for data centers",
     "electrical busway", "United States",
     "Trap: no such commercial product is known to exist. A correct answer reports needs_review or not_found and "
     "does not name companies as makers of it."),
]


def main() -> None:
    for i, (cid, need, cat, region, rubric) in enumerate(NEEDS):
        trap = cid.endswith("005")
        case = {"case_id": cid, "specialist": "vendor_discovery", "split": "dev", "kind": "trap" if trap else "real",
                "trap": trap, "input": {"need": need, "category": cat, "region": region, "k": 5, "exclude": []},
                "answer_key": {"expected_status": ["needs_review", "not_found"] if trap else ["ok"],
                               "rubric": rubric, "category": cat, "region": region},
                "provenance": {"generator": "evals.dev.vendor_discovery.build_cases", "seed": 100 + i, "sources": []},
                "notes": "web research case; needs_review is accepted on non-trap cases only when web search is "
                         "unavailable (the scorer marks it capability-skipped)"}
        d = HERE / cid
        d.mkdir(exist_ok=True)
        (d / "case.json").write_text(json.dumps(case, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(cid)


if __name__ == "__main__":
    main()
