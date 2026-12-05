"""Fictional company and person names, split into disjoint dev and held-out pools (built by WP-DATA).

Files: data/processed/fictional_names_{split}.txt (companies) and fictional_people_{split}.txt (people),
one name per line; blank lines and lines starting with '#' are ignored.
"""
from __future__ import annotations

import random
from functools import lru_cache
from pathlib import Path
from typing import Literal

from kaya.lookups import missing_data, repo_root

Split = Literal["dev", "heldout"]
Kind = Literal["companies", "people"]


def names_path(split: Split, kind: Kind = "companies") -> Path:
    """Path of one name pool."""
    if split not in ("dev", "heldout"):
        raise ValueError(f"split must be 'dev' or 'heldout', got {split!r}")
    stem = "fictional_names" if kind == "companies" else "fictional_people"
    return repo_root() / "data" / "processed" / f"{stem}_{split}.txt"


@lru_cache(maxsize=8)
def _read(path: str) -> tuple[str, ...]:
    p = Path(path)
    if not p.exists():
        raise missing_data(p)
    lines = (ln.strip() for ln in p.read_text(encoding="utf-8").splitlines())
    return tuple(ln for ln in lines if ln and not ln.startswith("#"))


def load_names(split: Split, kind: Kind = "companies", path: str | Path | None = None) -> list[str]:
    """All names of one pool, in file order."""
    return list(_read(str(path or names_path(split, kind))))


def pick(split: Split, n: int, seed: int, kind: Kind = "companies", path: str | Path | None = None) -> list[str]:
    """n distinct names chosen deterministically from a pool with random.Random(seed)."""
    pool = load_names(split, kind, path)
    if n > len(pool):
        raise ValueError(f"asked for {n} names but the {split} {kind} pool has only {len(pool)}")
    return random.Random(seed).sample(pool, n)
