"""Deterministic parse of the SUBMITTALS paragraph of a UFGS-style specification section (#2, WP-B).

Two readers, same output: `parse_sec_xml` reads SpecsIntact `.SEC` XML exactly (LST/SUB headings, ITM items, "G"
classification); `parse_pdf_pages` reads the line structure of a spec PDF. Both return `RawItem`s; the LLM is never
needed to find items or SD codes.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

SD_RE = re.compile(r"SD[-\s]?(\d{1,2})\b\s*(.*)", re.I)
MAX_SD = 11


@dataclass
class RawItem:
    """One submittal item as written in the SUBMITTALS paragraph."""

    sd_type: str  # "SD-03"
    sd_title: str
    description: str
    government_approval: bool
    classification: str | None  # text after the description, e.g. "G, [_____]" or "S"
    paragraph_ref: str  # the SUBMITTALS paragraph (e.g. "1.4")
    page: int | None = None


def sd_code(num: str | int) -> str | None:
    """"3" -> "SD-03"; None when outside SD-01..SD-11."""
    n = int(num)
    return f"SD-{n:02d}" if 1 <= n <= MAX_SD else None


def _ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _text(el: ET.Element) -> str:
    """Flatten an element to text, skipping editor notes."""
    parts: list[str] = []

    def walk(e: ET.Element) -> None:
        if e.tag in ("NTE", "AST"):
            return
        if e.tag == "ENG":
            parts.append("(" + "".join(e.itertext()) + ")")
            return
        parts.append(e.text or "")
        for ch in e:
            walk(ch)
            parts.append(ch.tail or "")

    walk(el)
    return _ws("".join(parts))


def _title_of(el: ET.Element) -> str:
    t = el.find("TTL")
    return _ws("".join(t.itertext())) if t is not None else ""


def parse_sec_xml(data: bytes) -> tuple[str, list[RawItem]]:
    """(section number, items) from SpecsIntact .SEC bytes. Items come from the Part 1 paragraph titled SUBMITTALS."""
    text = re.sub(r"^<\?xml[^>]*\?>", "", data.decode("cp1252", errors="replace").lstrip())
    root = ET.fromstring(text)
    scn = root.find(".//SCN")
    number = re.sub(r"^\s*SECTION\s+", "", _ws("".join(scn.itertext())), flags=re.I) if scn is not None else ""
    items: list[RawItem] = []
    prt = next((p for p in root.iter("PRT") if re.match(r"PART\s+1\b", _title_of(p))), None)
    if prt is None:
        return number, items
    for n, spt in enumerate(prt.findall("SPT"), 1):
        ttl = spt.find("TTL")
        if ttl is not None and _ws("".join(ttl.itertext())).upper() == "SUBMITTALS":
            items += _items_of(spt, f"1.{n}")
    return number, items


def _items_of(spt: ET.Element, ref: str) -> list[RawItem]:
    out: list[RawItem] = []
    code, title = None, ""
    for el in spt.iter():
        if el.tag == "LST" and el.find("SUB") is not None:
            m = SD_RE.match(_text(el.find("SUB")))
            code, title = (sd_code(m.group(1)), m.group(2)) if m else (None, "")
        elif el.tag == "ITM" and code:
            subs = el.findall("SUB")
            if not subs:
                continue
            desc = _text(subs[0])
            between = _ws((subs[0].tail or "").strip("; "))
            if between.strip(", ;"):
                desc = f"{desc}{between}" if between.startswith(",") else f"{desc} {between}"
            cls = _text(subs[1]) if len(subs) > 1 else None
            out.append(RawItem(code, title, desc, bool(cls and cls.startswith("G")), cls, ref))
    return out


# ------------------------------------------------------------------ PDF

_HEAD_RE = re.compile(r"^\s*(\d\.\d{1,2}(?:\.\d{1,2}){0,4})\s{2,}(\S.*)$")
_NOISE_RE = re.compile(r"^(SECTION\s+\d{2}\s\d{2}\s\d{2}(\.\d{2}\s\d{2})?\s+Page\s+\d+|UFGS-\d{2}\s\d{2}\s\d{2}.*|"
                       r"USACE\s*/\s*NAVFAC.*|-- End of Section.*)$", re.I)
_CLASS_RE = re.compile(r"^(?P<d>.+?)\s*;\s*(?P<c>(?:G|S)\b.*)$")
_CONT_END = re.compile(r"(,|\band|\bof|\bfor|\bor|\bthe|\bto|-)$", re.I)


def parse_pdf_pages(pages: list[str]) -> tuple[list[RawItem]]:
    """Items from the page texts of a spec PDF: lines after the SD headings of the 1.x SUBMITTALS paragraph.

    An item is one line (or wrapped lines) ending at a classification ("; G, [_____]") or, when it carries none, at a
    line that does not end in a connector. Returns a 1-tuple so callers can unpack (items,).
    """
    lines: list[tuple[int, str]] = []
    in_note = False
    for pno, page in enumerate(pages, 1):
        for raw in page.splitlines():
            s = raw.strip()
            if re.fullmatch(r"\*{10,}", s.strip("[] ")):
                in_note = not in_note
                continue
            s = re.sub(r"(?<![_\[])\s*[\[\]]+\s*$", "", re.sub(r"^[\[\]\s]+", "", s))  # editor-option brackets
            if s and not in_note and not _NOISE_RE.match(s):
                lines.append((pno, s))
    out: list[RawItem] = []
    ref = None
    code, title = None, ""
    buf: list[str] = []
    buf_page = 0

    def flush() -> None:
        nonlocal buf
        if buf and code and ref:
            joined = _ws(" ".join(buf))
            m = _CLASS_RE.match(joined)
            desc, cls = (m.group("d"), m.group("c")) if m else (joined, None)
            out.append(RawItem(code, title, _ws(desc), bool(cls and cls.startswith("G")), cls, ref, buf_page))
        buf = []

    for pno, s in lines:
        h = _HEAD_RE.match(s)
        if h and h.group(1).startswith("1."):
            flush()
            ref = h.group(1) if h.group(2).strip().upper() == "SUBMITTALS" else None
            code, title = None, ""
            continue
        if ref is None:
            continue
        m = SD_RE.match(s) if s.upper().startswith("SD") else None
        if m and not buf_is_open(buf):
            flush()
            code, title = sd_code(m.group(1)), m.group(2)
            continue
        if code is None:
            continue
        if not buf:
            buf_page = pno
        buf.append(s)
        if _CLASS_RE.match(_ws(" ".join(buf))) or not _CONT_END.search(s):
            flush()
    flush()
    return (out,)


def buf_is_open(buf: list[str]) -> bool:
    """True when the buffered lines end in a connector, so the next line continues the item."""
    return bool(buf) and bool(_CONT_END.search(buf[-1])) and not _CLASS_RE.match(_ws(" ".join(buf)))
