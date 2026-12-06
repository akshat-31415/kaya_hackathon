"""Deterministic core of #8 sanctions_debarment_screen: bands, de-duplication and verdict application."""
from __future__ import annotations

import re
from typing import Any

THRESHOLD = 85.0
STRONG = 95.0


def band(score: float) -> str:
    """"strong" (>= 95), "borderline" (85 to under 95) or "none"."""
    if score >= STRONG:
        return "strong"
    if score >= THRESHOLD:
        return "borderline"
    return "none"


def _kind(m: Any) -> str:
    """Group key for the same underlying entry: the SDN list appears in both files, other lists once each."""
    if "SDN" in (m.list_name or "") and "Sectoral" not in m.list_name and "Non-SDN" not in m.list_name:
        return "sdn"
    return m.list_name


def dedupe(matches: list[Any]) -> list[Any]:
    """One hit per (query, list, entry): prefer the OFAC file row over the CSL copy of the same SDN entry."""
    best: dict[tuple, Any] = {}
    for m in matches:
        key = (m.query, _kind(m), str(m.entry_id) or re.sub(r"\W+", "", m.primary_name.lower()))
        cur = best.get(key)
        if cur is None or (m.score, m.source_file.startswith("ofac")) > (cur.score, cur.source_file.startswith("ofac")):
            best[key] = m
    return sorted(best.values(), key=lambda m: (m.query, -m.score, m.source_file, m.row))


def borderline(matches: list[Any]) -> list[Any]:
    """Matches whose score is 85 to under 95: the only ones the light model may adjudicate."""
    return [m for m in matches if band(m.score) == "borderline"]


def apply_verdicts(matches: list[Any], verdicts: dict[int, str]) -> list[Any]:
    """Drop a borderline match only when the verdict (keyed by index in `matches`) is exactly "different".

    Strong matches are never dropped; "same", "unclear" and missing verdicts keep the match.
    """
    return [m for i, m in enumerate(matches) if not (band(m.score) == "borderline" and verdicts.get(i) == "different")]


def split_programs(programs: str | None) -> list[str]:
    """"SDGT] [IRGC" or "CUBA; IRAN" -> ["SDGT", "IRGC"] / ["CUBA", "IRAN"]."""
    if not programs:
        return []
    return [p.strip(" []") for p in re.split(r"\]\s*\[|;", programs) if p.strip(" []")]


def clear_names(names: list[str], kept: list[Any]) -> list[str]:
    """Queried names with no kept match, in input order, without duplicates."""
    hit = {m.query for m in kept}
    return list(dict.fromkeys(n for n in names if n not in hit))
