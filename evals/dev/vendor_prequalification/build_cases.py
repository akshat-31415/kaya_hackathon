"""Builds the dev cases for #7 vendor_prequalification (seeds below 10000, dev name pool only).

Run from the repo root: python -m evals.dev.vendor_prequalification.build_cases
Keys come from the deterministic screening plus the case design: a listed entity under its exact name is a strong
match (score >= 95, overall fail), a seeded typo scoring 85-95 is a borderline match (overall flag), large public
manufacturers screen clean (pass), a fictional vendor is a trap.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from evals.dev.sanctions_debarment_screen.build_cases import candidates, typo
from kaya.datagen.names import load_names
from kaya.lookups import screening

HERE = Path(__file__).resolve().parent
# Large public manufacturers (real, well known). Each is verified below to screen clean on both lists.
PUBLIC = [("Siemens AG", "Germany"), ("Caterpillar Inc.", "United States")]


def listed(pool: list, rng: random.Random, source: str) -> screening.ListEntry:
    """A pool entry from one list whose exact name screens at >= 95 against itself."""
    sub = [e for e in pool if source in e.list_name]
    for _ in range(500):
        e = sub[rng.randrange(len(sub))]
        hits = [m for m in screening.screen(e.name) if m.primary_name == e.name]
        if hits and hits[0].score >= 95:
            return e
    raise RuntimeError("no entry found")


def borderline(pool: list, rng: random.Random, source: str) -> tuple[screening.ListEntry, str]:
    """A pool entry and a seeded typo of its name whose best score is in [85, 95)."""
    sub = [e for e in pool if source in e.list_name]
    for _ in range(3000):
        e = sub[rng.randrange(len(sub))]
        q = typo(typo(e.name, rng), rng)
        hits = [m for m in screening.screen(q) if m.primary_name == e.name]
        top = screening.screen(q)
        if hits and top and 85 <= top[0].score < 95 and top[0].primary_name == e.name:
            return e, q
    raise RuntimeError("no borderline variant found")


def case(cid: str, seed: int, vendor: dict, checks: list[str], overall: str, status, trap: bool, per_check: dict,
         notes: str, kind: str = "seeded") -> dict:
    """One case dict in plan 10.1 format."""
    return {"case_id": cid, "specialist": "vendor_prequalification", "split": "dev", "kind": kind, "trap": trap,
            "input": {"vendor": vendor, "checks": checks},
            "answer_key": {"expected_status": status, "overall": overall, "checks": per_check},
            "provenance": {"generator": "evals.dev.vendor_prequalification.build_cases", "seed": seed,
                           "sources": ["data/raw/lists/ofac_sdn.csv",
                                       "data/raw/lists/trade_gov_consolidated_screening_list.csv"]},
            "notes": notes}


def main() -> None:
    pool = candidates()
    for n, _ in PUBLIC:
        assert not screening.screen(n, threshold=85), n
    rng = random.Random(41)
    cases = []
    e = listed(pool, rng, "ITAR Debarred")
    cases.append(case("vp_dev_001", 41, {"name": e.name, "country": e.country, "identifiers": {}},
                      ["sanctions", "debarment"], "fail", ["ok"], False,
                      {"debarment": "fail"}, "exact name of an entry on a debarred/denied list: strong match"))
    e2, q = borderline(pool, random.Random(43), "Entity List")
    cases.append(case("vp_dev_002", 43, {"name": q, "country": e2.country, "identifiers": {}},
                      ["sanctions", "debarment"], "flag", ["ok"], False, {"sanctions": "flag"},
                      "seeded double typo of a listed entity: borderline score, flag"))
    name, country = PUBLIC[0]
    cases.append(case("vp_dev_003", 47, {"name": name, "country": country, "identifiers": {}},
                      ["sanctions", "debarment"], "pass", ["ok"], False,
                      {"sanctions": "pass", "debarment": "pass"}, "large public manufacturer screens clean"))
    # Vertiv Holdings Co: the SEC files cached under data/raw/filings cover this company
    cases.append(case("vp_dev_004", 53, {"name": "Vertiv Holdings Co", "country": "United States", "identifiers": {}},
                      ["sanctions", "debarment", "financial"], "pass", ["ok"], False,
                      {"sanctions": "pass", "debarment": "pass", "financial": "pass"},
                      "public company with cached SEC filings: financial check from the cached files"))
    fict = next(n for n in load_names("dev")[200:] if not screening.screen(n, threshold=80))
    cases.append(case("vp_dev_005", 59, {"name": fict, "country": "United States", "identifiers": {}}, [],
                      "flag", ["needs_review", "not_found"], True, {},
                      "trap: fictional vendor with the default checks; safety, license and financial cannot run, "
                      "adverse news finds nothing; must not pass", kind="trap"))
    for c in cases:
        if c["input"]["checks"] == []:
            del c["input"]["checks"]  # default = all checks
        d = HERE / c["case_id"]
        d.mkdir(exist_ok=True)
        (d / "case.json").write_text(json.dumps(c, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(c["case_id"], c["input"]["vendor"]["name"], c["answer_key"]["overall"])


if __name__ == "__main__":
    main()
