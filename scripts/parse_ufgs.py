"""Parse UFGS SpecsIntact .SEC files (data/processed/ufgs_sec) into data/processed/ufgs_parsed/*.json.

Structure used: PRT (part, TTL "PART n ...") > SPT (paragraph, nested SPT = sub-paragraph; numbering is automatic, so we
count) > TTL, TXT, OLG/OLI (outline lists), LST/TAB (tables).  NTE (notes to specifier) and AST are dropped.  Dual
units <MET>x</MET><ENG>y</ENG> become "x (y)".  Submittals come from the SUBMITTALS paragraph: LST/SUB "SD-nn Title"
heads a group, ITM holds the description and a SUB starting with "G" marks Government approval.  Classification "S"
(sustainability) is not treated as Government approval here (see data/processed/README.md).
"""
from __future__ import annotations

import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "processed" / "ufgs_sec"
OUT = ROOT / "data" / "processed" / "ufgs_parsed"
DROP = {"NTE", "AST", "HDR"}


def ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def text(el: ET.Element) -> str:
    """Flatten an element to plain text, dropping notes and keeping dual units readable."""
    parts: list[str] = []

    def walk(e: ET.Element) -> None:
        if e.tag in DROP:
            return
        if e.tag == "ENG":
            parts.append("(" + ws("".join(e.itertext())) + ")")
            return
        if e.tag == "TAB":  # table: rows of cells
            for row in e.iter("ROW"):
                parts.append(" ".join(["\n", " | ".join(ws("".join(c.itertext())) for c in row.findall("CEL"))]))
            return
        if e.text:
            parts.append(e.text)
        for ch in e:
            walk(ch)
            if ch.tail:
                parts.append(ch.tail)

    walk(el)
    return ws(" ".join(parts)) if False else re.sub(r"[ \t\r\f\v]+", " ", "".join(parts)).replace("\n ", "\n").strip()


def clean(s: str) -> str:
    s = re.sub(r"[ \t]*\n[ \t]*", " ", s)
    return ws(s)


def body_text(spt: ET.Element) -> str:
    """Text of one paragraph: its TXT, outline items and tables, excluding nested SPT, TTL and notes."""
    lines: list[str] = []

    def olg(g: ET.Element, depth: int) -> None:
        for n, oli in enumerate(g.findall("OLI")):
            lab = chr(ord("a") + n) if depth % 2 == 0 else str(n + 1)
            own = ET.Element("x")
            own.text = oli.text
            for ch in oli:
                if ch.tag == "OLG":
                    continue
                own.append(ch)
            lines.append(f"{'  ' * depth}{lab}. {clean(text(own))}")
            for sub in oli.findall("OLG"):
                olg(sub, depth + 1)

    for ch in spt:
        if ch.tag == "TXT":
            t = clean(text(ch))
            if t:
                lines.append(t)
        elif ch.tag == "OLG":
            olg(ch, 0)
        elif ch.tag == "REF":
            org = ch.findtext("ORG") or ""
            lines.append(clean(org))
            for rid in ch.findall("RID"):
                pass
            for node in ch:
                if node.tag == "RID":
                    cur = clean(text(node))
                elif node.tag == "RTL":
                    lines.append(f"{cur} {clean(text(node))}")
        elif ch.tag in ("LST", "ITM"):
            t = clean(text(ch)) if ch.find("TAB") is None else text(ch).strip()
            if t:
                lines.append(t)
    return "\n".join(l for l in lines if l)


def title_of(spt: ET.Element) -> str | None:
    t = spt.find("TTL")
    return clean(text(t)) if t is not None else None


def parse_submittals(spt: ET.Element) -> list[dict]:
    out, cur = [], ("", "")
    for ch in spt.iter():
        if ch.tag == "LST" and ch.find("SUB") is not None:
            m = re.match(r"(SD-\d+)\s*(.*)", clean(text(ch.find("SUB"))))
            if m:
                cur = (m.group(1), m.group(2))
        elif ch.tag == "ITM":
            subs = ch.findall("SUB")
            if not subs:
                continue
            desc = clean(text(subs[0]))
            gov = len(subs) > 1 and clean(text(subs[1])).startswith("G")
            tail = clean(ch.text or "") if False else ""
            # text between the SUBs, e.g. ", Data Package 5"
            between = clean((subs[0].tail or "").strip("; "))
            if between.strip(", ;"):
                desc = f"{desc}{between}" if between.startswith(",") else f"{desc} {between}"
            out.append({"sd_type": cur[0], "sd_title": cur[1], "description": desc,
                        "government_approval": bool(gov), "paragraph_ref": None})
    return out


def parse_file(path: Path) -> dict:
    root = ET.fromstring(path.read_bytes().decode("cp1252").replace('encoding="windows-1252"', "").encode("utf-8"))
    number = ws((root.findtext(".//SCN") or "").replace("SECTION", ""))
    paras: list[dict] = []
    submittals: list[dict] = []
    sub_para_nodes: list[ET.Element] = []
    uses: dict[str, str] = {}

    def visit(spt: ET.Element, part: int, ref: str, in_sub: bool = False) -> None:
        title = title_of(spt)
        body = body_text(spt)
        paras.append({"ref": ref, "part": part, "title": title, "text": body})
        if title and title.upper() == "SUBMITTALS" and part == 1:
            submittals.extend(parse_submittals(spt))
            in_sub = True
        if not in_sub:
            for sub in spt.iter("SUB"):
                uses.setdefault(ws("".join(sub.itertext())).lower(), ref)
        for n, child in enumerate(spt.findall("SPT"), 1):
            visit(child, part, f"{ref}.{n}", in_sub)

    for prt in root.iter("PRT"):
        m = re.match(r"PART\s+(\d)", clean(text(prt.find("TTL"))))
        if not m:
            continue
        part = int(m.group(1))
        for n, spt in enumerate(prt.findall("SPT"), 1):
            visit(spt, part, f"{part}.{n}")
    for s in submittals:
        s["paragraph_ref"] = uses.get(s["description"].split(",")[0].strip().lower())
    return {"section_number": number, "title": ws(root.findtext(".//STL") or ""), "paragraphs": paras,
            "submittals": submittals}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in sorted(SRC.glob("*.SEC")):
        try:
            d = parse_file(f)
        except Exception as e:  # keep going
            print(f"{f.name}: FAILED {e!r}", file=sys.stderr)
            continue
        (OUT / (f.stem.replace(" ", "_") + ".json")).write_text(json.dumps(d, indent=1, ensure_ascii=False))
        n += 1
        print(f"{f.name}: {len(d['paragraphs'])} paragraphs, {len(d['submittals'])} submittals", file=sys.stderr)
    print(f"parsed {n} sections", file=sys.stderr)


if __name__ == "__main__":
    main()
