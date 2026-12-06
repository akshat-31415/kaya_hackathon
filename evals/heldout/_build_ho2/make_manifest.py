"""Write evals/heldout/MANIFEST_HO2.json: case ids, kinds, sources, seeds, doc formats. No answer contents."""
import json
import sys
from pathlib import Path
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import ABBREV, HELD

out = {"builder": "WP-HO2", "generated_by": "evals/heldout/_build_ho2/build_all.py", "seed_range": [30001, 30300], "specialists": {}}
total = 0
for spec, ab in ABBREV.items():
    cases = []
    for cd in sorted((HELD / spec).glob(f"{ab}_ho_*")):
        c = json.loads((cd / "case.json").read_text())
        fmts = sorted({p.suffix.lstrip(".").lower() for p in (cd / "docs").glob("*")}) if (cd / "docs").exists() else []
        cases.append({"case_id": c["case_id"], "kind": c["kind"], "trap": c["trap"], "seed": c["provenance"].get("seed"),
                      "sources": c["provenance"].get("sources", []), "doc_formats": fmts})
    out["specialists"][spec] = {"n_cases": len(cases), "n_traps": sum(1 for x in cases if x["trap"]), "cases": cases}
    total += len(cases)
out["total_cases"] = total
(HELD / "MANIFEST_HO2.json").write_text(json.dumps(out, indent=1))
print("manifest", total)
