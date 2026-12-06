import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from lib import *
out = {"builder": "WP-HO1", "inputs_commit": (INPUTS / "SOURCE_COMMIT.txt").read_text().strip(), "names": names_source(), "cases": []}
for spec in ABBR:
    for d in sorted((HELD / spec).glob(f"{ABBR[spec]}_ho_*")):
        c = json.load(open(d / "case.json"))
        out["cases"].append({"case_id": c["case_id"], "specialist": spec, "kind": c["kind"], "trap": c["trap"], "seed": c["provenance"]["seed"], "sources": c["provenance"].get("sources", []),
                             "doc_formats": sorted({f.suffix for f in (d / "docs").glob("*")}) if (d / "docs").exists() else []})
(HELD / "MANIFEST_HO1.json").write_text(json.dumps(out, indent=1))
print(len(out["cases"]), "cases in manifest")
