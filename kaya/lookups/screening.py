"""Screening against the OFAC SDN list and the trade.gov Consolidated Screening List (CSL).

Files (data/raw/lists/):
- ofac_sdn.csv: OFAC's SDN.CSV, no header row. Columns: ent_num, SDN_Name, SDN_Type, Program, Title, Call_Sign,
  Vess_type, Tonnage, GRT, Vess_flag, Vess_owner, Remarks ("-0-" = empty). Aliases sit in Remarks as "a.k.a. 'X'".
- trade_gov_consolidated_screening_list.csv: header row; aliases in alt_names separated by ";".

Each match carries the file, the 1-based data row (header excluded) and the matched name exactly as written in that
row, so a specialist can create evidence with a row locator that grounding can verify.
"""
from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz, process

from kaya.lookups import missing_data, repo_root

OFAC_COLUMNS = ["ent_num", "SDN_Name", "SDN_Type", "Program", "Title", "Call_Sign", "Vess_type", "Tonnage", "GRT",
                "Vess_flag", "Vess_owner", "Remarks"]

LEGAL_SUFFIXES = {
    "inc", "incorporated", "llc", "l l c", "ltd", "limited", "co", "corp", "corporation", "company", "gmbh", "ag",
    "sa", "s a", "sas", "sarl", "srl", "spa", "plc", "llp", "lp", "pte", "pty", "bv", "nv", "oy", "ab", "as", "kg",
    "jsc", "ojsc", "cjsc", "pjsc", "ooo", "oao", "zao", "fze", "fzco", "fzc", "lllp", "pvt", "private", "the",
    "sociedad", "anonima", "de", "cv", "s de rl", "kft", "zrt", "sp", "zoo", "tic", "san", "ve", "as",
}
_AKA_RE = re.compile(r"(?:a\.k\.a\.|f\.k\.a\.|n\.k\.a\.)\s*'([^']+)'", re.IGNORECASE)


@dataclass
class ListEntry:
    """One screening-list record."""

    list_name: str
    entry_id: str
    name: str
    aliases: list[str]
    programs: str
    country: str | None
    address: str | None
    source_file: str
    row: int
    entity_type: str | None = None


@dataclass
class Match:
    """A screening hit: the query, the list entry and the fuzzy score (0-100)."""

    query: str
    list_name: str
    matched_name: str
    score: float
    entry_id: str
    programs: str
    country: str | None
    address: str | None
    source_file: str
    row: int
    primary_name: str
    is_alias: bool = False
    country_match: bool | None = None
    raw_line: str = ""
    extra: dict = field(default_factory=dict)


def normalize_name(name: str) -> str:
    """Lower-case, strip accents, punctuation and legal suffixes ("Acme Corp., Ltd." -> "acme")."""
    t = unicodedata.normalize("NFKD", name or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = t.replace("&", " and ")
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    tokens = t.split()
    while len(tokens) > 1 and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    while len(tokens) > 1 and tokens[0] == "the":
        tokens.pop(0)
    return " ".join(tokens)


def _clean(v: str | None) -> str:
    v = (v or "").strip()
    return "" if v == "-0-" else v


def default_paths() -> tuple[Path, Path]:
    """(OFAC SDN path, CSL path) in the repo."""
    base = repo_root() / "data" / "raw" / "lists"
    return base / "ofac_sdn.csv", base / "trade_gov_consolidated_screening_list.csv"


def _country_from_address(addr: str) -> str | None:
    if not addr:
        return None
    first = addr.split(";")[0].strip()
    last = first.rsplit(",", 1)[-1].strip()
    return last or None


@lru_cache(maxsize=4)
def load_ofac(path: str | None = None) -> tuple[ListEntry, ...]:
    """Load the OFAC SDN CSV (no header)."""
    p = Path(path) if path else default_paths()[0]
    if not p.exists():
        raise missing_data(p, owner="P0 (data/raw/lists)")
    out: list[ListEntry] = []
    with open(p, encoding="utf-8", errors="replace", newline="") as fh:
        for i, rec in enumerate(csv.reader(fh), start=1):
            if len(rec) < 2 or not rec[0].strip().isdigit():
                continue
            rec = (rec + [""] * 12)[:12]
            d = dict(zip(OFAC_COLUMNS, rec))
            remarks = _clean(d["Remarks"])
            out.append(ListEntry(
                list_name="OFAC SDN", entry_id=d["ent_num"].strip(), name=_clean(d["SDN_Name"]),
                aliases=_AKA_RE.findall(remarks), programs=_clean(d["Program"]), country=None, address=None,
                source_file=p.name, row=i, entity_type=_clean(d["SDN_Type"]) or "entity"))
    return tuple(out)


@lru_cache(maxsize=4)
def load_csl(path: str | None = None) -> tuple[ListEntry, ...]:
    """Load the trade.gov Consolidated Screening List CSV (header row; data rows numbered from 1)."""
    p = Path(path) if path else default_paths()[1]
    if not p.exists():
        raise missing_data(p, owner="P0 (data/raw/lists)")
    out: list[ListEntry] = []
    with open(p, encoding="utf-8", errors="replace", newline="") as fh:
        for i, d in enumerate(csv.DictReader(fh), start=1):
            name = (d.get("name") or "").strip()
            if not name:
                continue
            addr = (d.get("addresses") or "").strip()
            country = _country_from_address(addr) or (d.get("nationalities") or d.get("citizenships") or "").strip() or None
            aliases = [a.strip() for a in (d.get("alt_names") or "").split(";") if a.strip()]
            out.append(ListEntry(
                list_name=(d.get("source") or "CSL").strip(), entry_id=(d.get("entity_number") or d.get("_id") or "").strip(),
                name=name, aliases=aliases, programs=(d.get("programs") or "").strip(), country=country,
                address=addr or None, source_file=p.name, row=i, entity_type=(d.get("type") or "").strip() or None))
    return tuple(out)


@lru_cache(maxsize=4)
def _index(ofac_path: str | None, csl_path: str | None) -> tuple[list[str], list[tuple[ListEntry, str, bool]]]:
    """Normalised names (primary and aliases) with a back-reference to their entry."""
    names: list[str] = []
    refs: list[tuple[ListEntry, str, bool]] = []
    entries: list[ListEntry] = []
    for loader, pth in ((load_ofac, ofac_path), (load_csl, csl_path)):
        try:
            entries.extend(loader(pth))
        except FileNotFoundError:
            if pth:  # an explicitly requested file must exist
                raise
    if not entries:
        raise missing_data(default_paths()[0], owner="P0 (data/raw/lists)")
    for e in entries:
        for raw, is_alias in [(e.name, False)] + [(a, True) for a in e.aliases]:
            n = normalize_name(raw)
            if n:
                names.append(n)
                refs.append((e, raw, is_alias))
    return names, refs


def screen(name: str, threshold: float = 85, country: str | None = None, limit: int = 10,
           ofac_path: str | None = None, csl_path: str | None = None) -> list[Match]:
    """Screen one name against both lists. Returns matches with token_set_ratio >= threshold, best first.

    `country`, when given, does not filter; it sets `country_match` and breaks ties in favour of matching entries.
    """
    q = normalize_name(name)
    if not q:
        return []
    names, refs = _index(ofac_path, csl_path)
    hits = process.extract(q, names, scorer=fuzz.token_set_ratio, score_cutoff=threshold, limit=max(limit * 5, 50))
    best: dict[tuple[str, int], Match] = {}
    for _, tsr, idx in hits:
        e, raw, is_alias = refs[idx]
        # token_set_ratio is 100 whenever one name's tokens are a subset of the other's ("acme" vs "acme global
        # trading"), so cap it at the token_sort_ratio + 15: subset matches of very different length drop out.
        score = round(min(tsr, fuzz.token_sort_ratio(q, names[idx]) + 15), 1)
        if score < threshold:
            continue
        cm = None
        if country:
            c = country.strip().lower()
            cm = c == (e.country or "").lower() or (bool(e.address) and c in (e.address or "").lower())
        key = (e.source_file, e.row)
        if key in best and best[key].score >= score:
            continue
        best[key] = Match(query=name, list_name=e.list_name, matched_name=raw, score=score, entry_id=e.entry_id,
                          programs=e.programs, country=e.country, address=e.address, source_file=e.source_file,
                          row=e.row, primary_name=e.name, is_alias=is_alias, country_match=cm, raw_line=raw,
                          extra={"entity_type": e.entity_type, "token_set_ratio": tsr})
    ranked = sorted(best.values(), key=lambda m: (-m.score, not bool(m.country_match), m.source_file, m.row))
    return ranked[:limit]
