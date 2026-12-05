"""Extract bid tabulations (data/raw/bidtabs/*.pdf) to CSV under data/processed/bidtabs/ with pdfplumber.

Output per PDF stem: <stem>.csv with columns page,line_no,item_code,description,qty,unit,bidder,unit_price,extended
and <stem>_totals.csv with bidder,total,page.  Three layouts are handled (MS, CT, TN).  Page numbers are 1-based PDF
pages.  MS tables carry no extended amounts, so extended = qty * unit_price computed here (rounded to cents).
Nothing is guessed: a row whose numbers cannot be read is skipped and counted on stderr.
"""
from __future__ import annotations

import csv
import re
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "bidtabs"
OUT = ROOT / "data" / "processed" / "bidtabs"
COLS = ["page", "line_no", "item_code", "description", "qty", "unit", "bidder", "unit_price", "extended"]
EST = "ENGINEER'S ESTIMATE"
NUM = re.compile(r"^[\d,]*\.?\d+$")


def num(s: str) -> str:
    return s.replace("$", "").replace(",", "").strip("()")


def lines_of(words: list[dict], tol: float = 3.0) -> list[list[dict]]:
    """Group words into lines by their top coordinate."""
    out: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        if out and abs(out[-1][0]["top"] - w["top"]) <= tol:
            out[-1].append(w)
        else:
            out.append([w])
    return [sorted(l, key=lambda w: w["x0"]) for l in out]


# ---------------------------------------------------------------- MS
def parse_ms(pdf) -> tuple[list[list], list[list]]:
    rows, totals = [], []
    est_done = False
    for pno, page in enumerate(pdf.pages, 1):
        words = page.extract_words()
        hdr = [w for w in words if w["text"] in {str(i) for i in range(1, 10)} and w["x0"] > 500 and 80 < w["top"] < 100]
        if not hdr:
            continue
        hdr.sort(key=lambda w: w["x0"])
        hy = hdr[0]["top"]
        centers = [(w["x0"] + w["x1"]) / 2 for w in hdr]
        ids = [w["text"] for w in hdr]
        # bidder names: header words above the totals line, assigned to the nearest column centre
        names = {i: [] for i in ids}
        for w in words:
            if w["top"] < 60 and w["x0"] > 440:
                k = min(range(len(centers)), key=lambda j: abs((w["x0"] + w["x1"]) / 2 - centers[j]))
                names[ids[k]].append(w)
        bname = {i: " ".join(w["text"] for w in sorted(v, key=lambda w: (round(w["top"]), w["x0"]))) for i, v in names.items()}
        if not est_done:
            m = re.search(r"TRANSPORTATION:\s*\$([\d,\.]+)", page.extract_text())
            if m:
                totals.append([EST, num(m.group(1)), pno])
                est_done = True
        tot_words = [w for w in words if w["text"].startswith("$") and 60 < w["top"] < 80]
        tot_words.sort(key=lambda w: w["x0"])
        for w in tot_words[1:]:  # first is the engineer's estimate
            k = min(range(len(centers)), key=lambda j: abs((w["x0"] + w["x1"]) / 2 - 47 - centers[j] if False else w["x1"] - 50 - centers[j]))
            if not any(t[0] == bname[ids[k]] for t in totals):
                totals.append([bname[ids[k]], num(w["text"]), pno])
        body = [w for w in words if w["top"] > hy + 8 and w["top"] < page.height - 40]
        for line in lines_of(body):
            if not re.fullmatch(r"\d{4}", line[0]["text"]):
                continue
            ln, code = line[0]["text"], line[1]["text"]
            right = [w for w in line if w["x0"] > 400]
            qty = next((w for w in right if w["x0"] < 450 and NUM.match(w["text"])), None)
            unit = next((w for w in right if 440 <= w["x0"] < 500 and w["text"].isalpha()), None)
            desc = " ".join(w["text"] for w in line[2:] if w["x0"] < 400)
            prices = [w for w in right if w["x0"] >= 500 and NUM.match(w["text"])]
            if not (qty and unit):
                print(f"MS p{pno} line {ln}: skipped", file=sys.stderr)
                continue
            q = Decimal(num(qty["text"]))
            for w in prices:
                k = min(range(len(centers)), key=lambda j: abs(w["x1"] - 47 - centers[j] + 2))
                up = Decimal(num(w["text"]))
                ext = (q * up).quantize(Decimal("0.01"), ROUND_HALF_UP)
                rows.append([pno, ln, code, desc, num(qty["text"]), unit["text"], bname[ids[k]], num(w["text"]), ext])
    return rows, totals


# ---------------------------------------------------------------- CT
def parse_ct(pdf) -> tuple[list[list], list[list]]:
    rows, totals = [], []
    # page 1: ranking
    t1 = pdf.pages[0].extract_text()
    for m in re.finditer(r"^\d+ (.+?) \$([\d,]+\.\d\d) [\d.]+%$", t1, re.M):
        totals.append([m.group(1), num(m.group(2)), 1])
    for pno, page in enumerate(pdf.pages, 1):
        if pno == 1:
            continue
        words = page.extract_words()
        heads = sorted((w["top"] for w in words if w["text"] == "Line" and w["x0"] < 100 and w["top"] > 60))
        if not heads:
            continue
        for si, y0 in enumerate(heads):
            y1 = heads[si + 1] - 5 if si + 1 < len(heads) else page.height
            seg = [w for w in words if y0 - 2 <= w["top"] < y1]
            # bidder markers (n) and column starts from "Unit Price" headers
            marks = sorted([w for w in seg if re.fullmatch(r"\(\d+\)", w["text"]) and w["top"] < y0 + 12], key=lambda w: w["x0"])
            ups = sorted(w["x0"] for w in seg if w["text"] == "Unit" and y0 + 20 < w["top"] < y0 + 40 and w["x0"] > 290)
            if not marks or len(ups) < len(marks):
                continue
            hdr_words = [w for w in seg if w["top"] < y0 + 24 and w["x0"] > 290 and w not in marks]
            names = []
            for k, m in enumerate(marks):
                hi = marks[k + 1]["x0"] - 5 if k + 1 < len(marks) else 9999
                ws_ = [w for w in hdr_words if m["x0"] + 5 < w["x0"] < hi]
                names.append(" ".join(w["text"] for w in sorted(ws_, key=lambda w: (round(w["top"]), w["x0"]))))
            body_top = y0 + 50
            body = [w for w in seg if w["top"] > body_top]
            ls = lines_of(body, tol=2.0)
            # totals line
            for l in ls:
                if l[0]["text"] == "Contract" and len(l) > 1 and l[1]["text"] == "Totals":
                    vals = [w for w in l if w["text"].startswith("$")]
                    for w in vals:
                        k = max([j for j in range(len(ups)) if w["x1"] >= ups[j] + 12] or [0])
                        totals.append([names[k], num(w["text"]), pno])
            starts = [i for i, l in enumerate(ls) if re.fullmatch(r"\d{4}", l[0]["text"]) and l[0]["x0"] < 100 and len(l) > 1]
            for si2, i0 in enumerate(starts):
                i1 = starts[si2 + 1] if si2 + 1 < len(starts) else len(ls)
                block = ls[i0:i1]
                first = block[0]
                ln, code = first[0]["text"], first[1]["text"]
                qty_w = [w for w in first if 195 <= w["x0"] < 295 and w["x1"] < 300 and (NUM.match(w["text"]) or re.fullmatch(r"\([\d,\.]+\)", w["text"]))]
                if not qty_w:
                    print(f"CT p{pno} line {ln}: no qty", file=sys.stderr)
                    continue
                qty = num(qty_w[0]["text"])
                desc_parts, unit = [], ""
                for l in block[1:]:
                    for w in l:
                        if w["x0"] >= 255 and w["x1"] < 300 and not NUM.match(w["text"]):
                            unit = unit or w["text"]
                        elif w["x0"] < 255 and not NUM.match(w["text"]) or (w["x0"] < 255 and not w["text"].isdigit()):
                            desc_parts.append(w["text"])
                # description words on first line right of item id and left of qty
                desc_parts = [w["text"] for w in first if 170 < w["x0"] < 195] + desc_parts
                cells: dict[int, list[dict]] = {}
                for w in first:
                    if w["x1"] >= ups[0] + 12:
                        k = max([j for j in range(len(ups)) if w["x1"] >= ups[j] + 12] or [0])
                        cells.setdefault(k, []).append(w)
                for k, ws_ in cells.items():
                    ws_ = sorted(ws_, key=lambda w: w["x0"])
                    if len(ws_) < 2:
                        continue
                    up_w, ext_w = ws_[0], ws_[1]
                    upt = up_w["text"]
                    if upt.endswith("."):  # price wrapped to the next line
                        frag = next((w["text"] for l in block[1:] for w in l if abs(w["x1"] - up_w["x1"]) < 4 and re.fullmatch(r"\d+", w["text"])), None)
                        if frag is None:
                            continue
                        upt += frag
                    rows.append([pno, ln, code, " ".join(desc_parts).replace("  ", " "), qty, unit, names[k], num(upt), num(ext_w["text"])])
    return rows, totals


# ---------------------------------------------------------------- TN
QTY = re.compile(r"^([\d,]+\.\d+)\s*([A-Za-z][A-Za-z.\-/ ]*)$")
BID = re.compile(r"^(.+?) \$([\d,]+\.\d+) \$([\d,]+\.\d+)$")
TOT = re.compile(r"^(.+?) \$([\d,]+\.\d\d)$")


def parse_tn(pdf) -> dict[str, tuple[list[list], list[list]]]:
    """Return {contract_id: (rows, totals)}; contracts start at 'SUMMARY OF BIDS' pages."""
    out: dict[str, tuple[list[list], list[list]]] = {}
    cur = None
    for pno, page in enumerate(pdf.pages, 1):
        text = page.extract_text() or ""
        L = text.split("\n")
        if L and L[0].startswith("STATE OF TENNESSEE"):
            m = re.search(r"Contract\s+No\.\s+(CN\d+)", " ".join(L))
            cur = m.group(1) if m else f"UNKNOWN{pno}"
            out[cur] = ([], [])
            in_tot = False
            for l in L:
                if l.startswith("TOTAL CONTRACT"):
                    in_tot = True
                elif in_tot and TOT.match(l):
                    m2 = TOT.match(l)
                    out[cur][1].append([m2.group(1), num(m2.group(2)), pno])
            continue
        if cur is None:
            continue
        rows, totals = out[cur]
        pend: list[str] = []
        i = 0
        item = None
        in_total = None
        seq = len(set(r[1] for r in rows))
        while i < len(L):
            l = L[i]
            if l.startswith(("CONTRACT CN", "UNIT PRICE", "PAGE ", "MAINTENANCE CATEGORY")) or l.strip() == "":
                i += 1
                continue
            if l.startswith(("SUB-TOTAL", "TOTAL CONTRACT")):
                in_total = l
                i += 1
                continue
            if in_total:
                m = TOT.match(l)
                if m and l.startswith(("TOTAL",)) is False and in_total.startswith("TOTAL CONTRACT"):
                    pass
                i += 1
                continue
            m = QTY.match(l)
            if m and pend:
                seq += 1
                code, _, desc = " ".join(pend).partition(" ")
                item = (f"{seq:04d}", code, desc.strip(), num(m.group(1)), m.group(2).strip())
                pend = []
            elif item and BID.match(l):
                b = BID.match(l)
                rows.append([pno, item[0], item[1], item[2], item[3], item[4], b.group(1), num(b.group(2)), num(b.group(3))])
            else:
                if item and not BID.match(l):
                    item = None
                pend.append(l)
            i += 1
        # contract totals live on the last item page(s)
        if "TOTAL CONTRACT" in L:
            j = L.index("TOTAL CONTRACT")
            for l in L[j + 1:]:
                m = TOT.match(l)
                if m and not l.startswith("PAGE"):
                    totals.append([m.group(1), num(m.group(2)), pno])
    return out


def write(stem: str, rows: list[list], totals: list[list]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    seen: set[tuple[str, str]] = set()
    totals = [t for t in totals if not ((t[0], t[1]) in seen or seen.add((t[0], t[1])))]
    with (OUT / f"{stem}.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLS)
        w.writerows(rows)
    with (OUT / f"{stem}_totals.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["bidder", "total", "page"])
        w.writerows(totals)
    print(f"{stem}: {len(rows)} rows, {len(totals)} totals", file=sys.stderr)


def main() -> None:
    which = sys.argv[1:] or ["ms", "ct", "tn"]
    if "ms" in which:
        with pdfplumber.open(RAW / "msdot_110038301000.pdf") as pdf:
            write("msdot_110038301000", *parse_ms(pdf))
    if "ct" in which:
        with pdfplumber.open(RAW / "ctdot_0320-0017.pdf") as pdf:
            write("ctdot_0320-0017", *parse_ct(pdf))
    if "tn" in which:
        with pdfplumber.open(RAW / "tdot_20260814_SummaryOfBids.pdf") as pdf:
            res = parse_tn(pdf)
        stem = "tdot_20260814_SummaryOfBids"
        for n, (cid, (rows, totals)) in enumerate(res.items()):
            write(f"{stem}__{cid}", rows, totals)
            if n == 0:
                write(stem, rows, totals)


if __name__ == "__main__":
    main()
