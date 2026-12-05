"""Deterministic core of #6 vendor_discovery: name checks, domain de-duplication and ranking (pure Python)."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import urlparse

LEGAL_TAIL = {"inc", "incorporated", "llc", "ltd", "limited", "co", "corp", "corporation", "company", "plc", "lp",
              "llp", "gmbh", "sa", "ag", "the"}
_SECOND_LEVEL = {"co", "com", "org", "net", "gov", "edu", "ac"}


def norm(text: str) -> str:
    """Lower-case, accent-free text with punctuation collapsed to single spaces."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def core_name(name: str) -> str:
    """Normalised name without trailing legal suffixes ("Acme Power, Inc." -> "acme power")."""
    toks = norm(name).split()
    while len(toks) > 1 and toks[-1] in LEGAL_TAIL:
        toks.pop()
    return " ".join(toks)


def name_in_text(name: str, text: str) -> bool:
    """True when the vendor name (legal suffix optional) occurs in the text as whole words."""
    n = core_name(name)
    if len(n) < 3:
        return False
    return f" {n} " in f" {norm(text)} "


def surface_name(name: str, text: str) -> str | None:
    """The vendor name as it is written in `text` (case-insensitive, punctuation as in the text), or None.

    Matches the core name word by word and keeps a trailing legal suffix when the text has one, so the returned
    string is a verbatim substring of the text and can be cited and checked without any normalisation.
    """
    toks = core_name(name).split()
    if not toks or len(" ".join(toks)) < 3:
        return None
    suffix = "|".join(sorted(LEGAL_TAIL - {"the"}, key=len, reverse=True))
    pat = r"(?<![A-Za-z0-9])" + r"[\W_]+".join(re.escape(t) for t in toks) + rf"(?:[\s,]+(?:{suffix})\b\.?)?"
    m = re.search(pat, text, re.IGNORECASE)
    return m.group(0).strip() if m else None


def domain_of(url: str | None) -> str | None:
    """Registrable-looking domain of a URL ("https://www.a.example.co.uk/x" -> "example.co.uk"); None if unparsable."""
    if not url:
        return None
    host = (urlparse(url if "//" in url else "//" + url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    parts = [p for p in host.split(".") if p]
    if len(parts) < 2:
        return None
    if len(parts) >= 3 and parts[-2] in _SECOND_LEVEL and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


@dataclass
class Candidate:
    """A vendor candidate that already passed the name-in-snapshot check."""

    name: str
    website: str | None
    location: str | None
    reason: str
    evidence_ids: list[str] = field(default_factory=list)
    mentions: int = 1          # number of fetched pages that mention the name (computed in Python)
    relevance: float = 0.5     # model's 0..1 fit, used only to break ties
    region_hit: bool = False   # the stated location or quote contains a distinctive word of the requested region


def dedupe(cands: list[Candidate], exclude: list[str] | None = None) -> list[Candidate]:
    """Merge candidates with the same website domain or the same core name; drop excluded names.

    The merged entry keeps the first candidate's text, the union of evidence ids, the larger mention count.
    """
    skip = {core_name(e) for e in (exclude or []) if core_name(e)}
    out: list[Candidate] = []
    for c in cands:
        cn = core_name(c.name)
        if not cn or cn in skip:
            continue
        dom = domain_of(c.website)
        hit = next((o for o in out if core_name(o.name) == cn or (dom and domain_of(o.website) == dom)), None)
        if hit is None:
            out.append(c)
            continue
        hit.evidence_ids = list(dict.fromkeys(hit.evidence_ids + c.evidence_ids))
        hit.mentions = max(hit.mentions, c.mentions)
        hit.relevance = max(hit.relevance, c.relevance)
        hit.region_hit = hit.region_hit or c.region_hit
        hit.website = hit.website or c.website
        hit.location = hit.location or c.location
    return out


_REGION_STOP = {"united", "states", "region", "area", "north", "south", "east", "west", "northern", "southern",
                "eastern", "western", "america", "american", "usa", "central", "coast"}


def region_words(region: str) -> list[str]:
    """Distinctive words of a region string ("Pacific Northwest, USA" -> ["pacific", "northwest"])."""
    return [w for w in norm(region).split() if len(w) >= 4 and w not in _REGION_STOP]


def in_region(text: str, region: str) -> bool:
    """True when the text contains any distinctive word of the region (Python check, no model)."""
    t = f" {norm(text)} "
    return any(f" {w} " in t for w in region_words(region))


def rank(cands: list[Candidate], k: int) -> list[Candidate]:
    """Best first: region word present, more page mentions, stated location, model relevance, then name."""
    ordered = sorted(cands, key=lambda c: (not c.region_hit, -c.mentions, c.location is None, -c.relevance,
                                           c.name.lower()))
    return ordered[:max(0, k)]
