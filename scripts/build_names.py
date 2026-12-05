"""Deterministic fictional company and people name pools (plan.md 11.4, DATA.md).

dev pool: seed 1234 (< 10000); held-out pool: seed 20260 (>= 10000).  Pools share no coined first word and no full
name.  Every name is screened with rapidfuzz token_set_ratio against all names (and CSL alt names) in the OFAC SDN and
trade.gov consolidated screening list; a score >= 80 drops the candidate.
Run from the worktree root:  $KAYA_HOME/.venv/bin/python scripts/build_names.py
"""
from __future__ import annotations

import csv
import random
import sys
from pathlib import Path

from rapidfuzz import fuzz, process, utils

ROOT = Path(__file__).resolve().parent.parent
LISTS = ROOT / "data" / "raw" / "lists"
OUT = ROOT / "data" / "processed"
SEEDS = {"dev": 1234, "heldout": 20260}
N_COMPANIES, N_PEOPLE = 300, 100

ONSET = ["b", "br", "c", "d", "dr", "f", "g", "h", "j", "k", "l", "m", "n", "p", "r", "s", "t", "tr", "v", "w", "z"]
VOWEL = ["a", "e", "i", "o", "u", "a", "e", "i", "o", "ai", "ea", "io"]
CODA = ["", "", "", "n", "r", "l", "x", "s", "m"]
GENERIC = ["Power Systems", "Electric Supply", "Electrical Products", "Energy Solutions", "Switchgear Works",
           "Controls", "Industrial Supply", "Grid Equipment", "Power Equipment", "Electromechanical", "Manufacturing",
           "Engineering", "Transformer Company", "Generator Services", "Cable and Wire", "Technologies",
           "Distribution Equipment", "Power Products", "Industries", "Electric Works", "Energy Systems",
           "Backup Power", "Fabrication", "Mechanical Supply"]
PEOPLE_LAST_SUFFIX = ["son", "ford", "well", "man", "ley", "ton", "berg", "wick", "dale", "ner", "stone", "field"]


def coined(rng: random.Random, syllables: int | None = None) -> str:
    """Make a pronounceable made-up word of 2-3 syllables."""
    n = syllables or rng.choice([2, 2, 3])
    w = "".join(rng.choice(ONSET) + rng.choice(VOWEL) + (rng.choice(CODA) if i == n - 1 else rng.choice(["", "", "", "n"]))
                for i in range(n))
    return w.capitalize()


def load_listed_names() -> list[str]:
    """All entity names from the OFAC SDN and the CSL (names and alt names), lower-cased, de-duplicated."""
    names: set[str] = set()
    with (LISTS / "ofac_sdn.csv").open(newline="", encoding="utf-8", errors="replace") as f:
        for row in csv.reader(f):
            if len(row) > 1 and row[1].strip():
                names.add(row[1].strip())
    with (LISTS / "trade_gov_consolidated_screening_list.csv").open(newline="", encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f):
            if row.get("name"):
                names.add(row["name"].strip())
            for alt in (row.get("alt_names") or "").split(";"):
                if alt.strip():
                    names.add(alt.strip())
    return sorted(names)


def clean(candidates: list[str], listed: list[str]) -> list[str]:
    """Drop candidates whose best token_set_ratio against any listed name is >= 80."""
    keep = []
    for c in candidates:
        hit = process.extractOne(c, listed, scorer=fuzz.token_set_ratio, processor=utils.default_process, score_cutoff=80)
        if hit is None:
            keep.append(c)
    return keep


def build_pool(kind: str, listed: list[str], taken_first: set[str], taken_names: set[str]) -> tuple[list[str], list[str]]:
    rng = random.Random(SEEDS[kind])
    comps: list[str] = []
    firsts: set[str] = set()
    while len(comps) < N_COMPANIES:
        batch = []
        while len(batch) < 150:
            w = coined(rng)
            if w in firsts or w in taken_first or len(w) < 5:
                continue
            firsts.add(w)
            batch.append(f"{w} {rng.choice(GENERIC)}")
        comps += clean(batch, listed)
    comps = comps[:N_COMPANIES]
    people: list[str] = []
    seen_f: set[str] = set()
    while len(people) < N_PEOPLE:
        batch = []
        while len(batch) < 100:
            first = coined(rng, 2)
            last = coined(rng, 1) + rng.choice(PEOPLE_LAST_SUFFIX)
            if first in seen_f or first in taken_first:
                continue
            seen_f.add(first)
            batch.append(f"{first} {last.capitalize()}")
        people += clean(batch, listed)
    return comps, people[:N_PEOPLE]


def main() -> None:
    listed = load_listed_names()
    print(f"screening against {len(listed)} listed names", file=sys.stderr)
    taken_first: set[str] = set()
    for kind in ("dev", "heldout"):
        comps, people = build_pool(kind, listed, taken_first, set())
        taken_first |= {c.split()[0] for c in comps} | {p.split()[0] for p in people}
        (OUT / f"fictional_names_{kind}.txt").write_text("\n".join(comps) + "\n")
        (OUT / f"fictional_people_{kind}.txt").write_text("\n".join(people) + "\n")
        print(f"{kind}: {len(comps)} companies, {len(people)} people", file=sys.stderr)


if __name__ == "__main__":
    main()
