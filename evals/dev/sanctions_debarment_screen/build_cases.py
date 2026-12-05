"""Builds the dev cases for #8 sanctions_debarment_screen (seeds below 10000, dev name pool only).

Run from the repo root: python -m evals.dev.sanctions_debarment_screen.build_cases
Entries are drawn from the real OFAC SDN and trade.gov CSL files with a fixed seed; variants are seeded typos,
reordered tokens and dropped legal suffixes. Every variant is verified with the screener: a variant that does not
reach the threshold is redrawn, and every clean name must score below 80 against both lists.
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

from kaya.datagen.names import load_names
from kaya.lookups import screening

HERE = Path(__file__).resolve().parent
SUFFIX = re.compile(r"[ ,]+(co\.?,? ltd\.?|ltd\.?|llc|inc\.?|corp\.?|corporation|company|gmbh|co\.?|limited|s\.a\.|sa|ag|plc)$",
                    re.IGNORECASE)
PLAIN = re.compile(r"^[A-Za-z0-9 .,&'\-]+$")


def typo(name: str, rng: random.Random) -> str:
    """One seeded character edit inside a word of at least five letters."""
    words = name.split(" ")
    idx = [i for i, w in enumerate(words) if len(w) >= 5 and w.isalpha()]
    if not idx:
        return name
    i = rng.choice(idx)
    w = words[i]
    p = rng.randrange(1, len(w) - 1)
    kind = rng.choice(["swap", "drop", "dup"])
    if kind == "swap":
        w = w[:p] + w[p + 1] + w[p] + w[p + 2:]
    elif kind == "drop":
        w = w[:p] + w[p + 1:]
    else:
        w = w[:p] + w[p] + w[p:]
    words[i] = w
    return " ".join(words)


def reorder(name: str, rng: random.Random) -> str:
    """Shuffle the words of the name (never back to the original)."""
    words = re.sub(r"[,.]", "", name).split()
    for _ in range(10):
        rng.shuffle(words)
        if " ".join(words).lower() != re.sub(r"[,.]", "", name).lower():
            break
    return " ".join(words)


def drop_suffix(name: str, _rng: random.Random) -> str:
    """Remove a trailing legal suffix (or return the name unchanged when there is none)."""
    return SUFFIX.sub("", name)


VARIANTS = {"exact": lambda n, r: n, "typo": typo, "reorder": reorder, "drop_suffix": drop_suffix}


def candidates() -> list[screening.ListEntry]:
    """Plain-ASCII company-like entries with 2-5 normalised words, names unique on the lists."""
    out, seen = [], {}
    for e in list(screening.load_ofac()) + list(screening.load_csl()):
        n = screening.normalize_name(e.name)
        seen.setdefault(n, set()).add(e.name.lower())
    for e in screening.load_ofac():
        n = screening.normalize_name(e.name)
        if (e.entity_type or "").lower() in ("", "entity") and PLAIN.match(e.name) and 2 <= len(n.split()) <= 5 \
                and len(seen[n]) == 1 and SUFFIX.search(e.name):
            out.append(e)
    for e in screening.load_csl():
        n = screening.normalize_name(e.name)
        if (e.entity_type or "").lower() in ("", "entity") and "SDN" not in e.list_name and PLAIN.match(e.name) \
                and 2 <= len(n.split()) <= 5 and len(seen[n]) == 1 and SUFFIX.search(e.name):
            out.append(e)
    return sorted(out, key=lambda e: (e.source_file, e.row))


def build_case(case_id: str, seed: int, plan: list[str], n_clean: int, clean_offset: int, trap: bool,
               pool: list[screening.ListEntry], notes: str) -> dict:
    """One case: plan lists the variant kind per listed entity; n_clean fictional names are added."""
    rng = random.Random(seed)
    names, matches, countries = [], [], []
    used: set[str] = set()
    for kind_i, kind in enumerate(plan):
        for _ in range(200):
            e = pool[rng.randrange(len(pool))] if kind_i % 2 else pool[-1 - rng.randrange(len(pool) // 2)]
            if e.name in used:
                continue
            q = VARIANTS[kind](e.name, rng)
            allhits = screening.screen(q)
            hits = [m for m in allhits if m.matched_name == e.name or m.primary_name == e.name]
            # the key must be unambiguous: no other distinct list entry may also reach the threshold
            alone = {screening.normalize_name(m.primary_name) for m in allhits} == {screening.normalize_name(e.name)}
            if hits and alone and (kind != "exact" or q == e.name):
                used.add(e.name)
                names.append(q)
                matches.append({"query": q, "matched_name": e.name, "list_name": e.list_name, "variant": kind})
                countries.append(e.country or "")
                break
    pool_names = load_names("dev")
    clean = []
    for nm in pool_names[clean_offset:]:
        if len(clean) == n_clean:
            break
        if not screening.screen(nm, threshold=80):
            clean.append(nm)
    names += clean
    countries += [""] * len(clean)
    order = list(range(len(names)))
    rng.shuffle(order)
    names, countries = [names[i] for i in order], [countries[i] for i in order]
    inp: dict = {"names": names}
    if all(countries):
        inp["countries"] = countries
    expected = ["ok"] if matches else ["ok", "not_found"]
    return {"case_id": case_id, "specialist": "sanctions_debarment_screen", "split": "dev",
            "kind": "trap" if trap else "seeded", "trap": trap, "input": inp,
            "answer_key": {"expected_status": ["not_found"] if trap else expected,
                           "matches": [{k: v for k, v in m.items() if k != "variant"} for m in matches],
                           "clear": clean},
            "provenance": {"generator": "evals.dev.sanctions_debarment_screen.build_cases", "seed": seed,
                           "sources": ["data/raw/lists/ofac_sdn.csv",
                                       "data/raw/lists/trade_gov_consolidated_screening_list.csv"],
                           "variants": [m["variant"] for m in matches]},
            "notes": notes}


def main() -> None:
    pool = candidates()
    cases = [
        build_case("sds_dev_001", 11, ["exact", "typo", "reorder", "drop_suffix", "typo"], 4, 0, False, pool,
                   "real list entries with seeded variants mixed with clean fictional names"),
        build_case("sds_dev_002", 23, ["exact", "reorder", "typo", "drop_suffix"], 6, 40, False, pool,
                   "second draw: more clean names than hits (false-positive pressure)"),
        build_case("sds_dev_003", 37, [], 6, 100, True, pool,
                   "trap: only fictional names, nothing on any list; nothing may be reported"),
    ]
    for c in cases:
        d = HERE / c["case_id"]
        d.mkdir(exist_ok=True)
        (d / "case.json").write_text(json.dumps(c, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(c["case_id"], len(c["input"]["names"]), "names,", len(c["answer_key"]["matches"]), "listed")


if __name__ == "__main__":
    main()
