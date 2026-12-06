"""Deterministic core of the bid specialists: price-table parsing and arithmetic checks (no LLM, no engine imports).

Used by bid_math_checker (#17), bid_exclusions_extractor (#16, bidder name only) and bid_leveling (#15).

Table parsing works on a grid of cell strings (a list of rows). `grids_from_pdf` and `grids_from_xlsx` produce grids
with locators; `parse_grid` turns one grid into bid lines; `check_bid_lines` runs the checks.

Check rules (all computed here, never by the model):
- extension: quantity x unit price differs from the stated extended price by more than 1.1 cents.
- sum: the stated bid total differs from the sum of the stated line extensions by more than 1.1 cents.
- unit_mismatch: the unit differs from the unit the other bidders use on the same line (after unit synonyms).
- outlier: the unit price is above 2x or below 0.5x the median of the other bidders' unit prices on the same line
  (needs at least two other bidders; skipped when the unit is mismatched).
- unbalanced: a high outlier (above 2x the median) from a bidder whose total is not above the median of the other
  bidders' totals, who also has low outliers (below 0.5x) elsewhere whose money deficit is at least half of this
  line's money excess: a price shifted between lines.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Any, Iterable

from rapidfuzz import fuzz

TOL = 0.011
HIGH, LOW = 2.0, 0.5

_HEADER_SYNONYMS: dict[str, tuple[str, ...]] = {
    "bidder": ("bidder", "contractor", "bidder name", "company", "vendor", "supplier"),
    "line_no": ("item", "item no", "item #", "line", "line no", "line #", "no", "#", "ref", "pay item", "sl no", "s no"),
    "description": ("description", "item description", "description of work", "scope", "work item", "scope item",
                    "description of item", "particulars", "item name"),
    "qty": ("qty", "quantity", "quantities", "approx quantity", "est qty"),
    "unit": ("unit", "uom", "u m", "unit of measure", "units", "measure"),
    "unit_price": ("unit price", "unit cost", "price per unit", "rate", "unit rate", "price each", "price"),
    "extended": ("extended", "extension", "amount", "total", "line total", "ext price", "extended price", "ext",
                 "total price", "extended amount", "total cost", "line amount", "cost"),
}
_NOT_PRICE_WORDS = re.compile(r"^(excl(uded)?\.?|n/?i|nic|n/?a|none|incl(uded)?\.?|by others|-+|—|tbd|nb|no bid|"
                              r"not included)$", re.I)
_TOTAL_ROW = re.compile(r"^\W*(grand\s+total|total\b|bid\s+total|base\s+bid\b|bid\s+price|total\s+bid)", re.I)
_TOTAL_STRONG = re.compile(r"grand|bid|base|contract|lump", re.I)
_TOTAL_PARTIAL = re.compile(r"alternate|option|add\b|deduct|tax|sub-?\s*total|per\b", re.I)
_SUBTOTAL_ROW = re.compile(r"sub-?\s*total", re.I)

_UNIT_CANON = {
    "ea": "each", "each": "each", "unit": "each", "no": "each", "pc": "each", "pcs": "each", "set": "set",
    "ls": "lump sum", "lump sum": "lump sum", "lump": "lump sum", "lot": "lump sum", "l s": "lump sum",
    "lf": "linear foot", "ft": "linear foot", "linear foot": "linear foot", "linear feet": "linear foot",
    "lin ft": "linear foot", "foot": "linear foot", "feet": "linear foot", "m": "meter", "meter": "meter",
    "sy": "square yard", "sq yd": "square yard", "square yard": "square yard", "sf": "square foot",
    "sq ft": "square foot", "square foot": "square foot", "cy": "cubic yard", "cu yd": "cubic yard",
    "cubic yard": "cubic yard", "ton": "ton", "tons": "ton", "tn": "ton", "hr": "hour", "hrs": "hour",
    "hour": "hour", "hours": "hour", "day": "day", "days": "day", "mo": "month", "month": "month",
    "lb": "pound", "lbs": "pound", "pound": "pound", "gal": "gallon", "gallon": "gallon", "kw": "kw", "kva": "kva",
}


def norm_unit(unit: str | None) -> str:
    """Canonical unit name ('LF', 'ft.' and 'linear feet' all give 'linear foot'); unknown units are lower-cased."""
    u = re.sub(r"(?<=\b[a-z])\.(?=[a-z]\b)", "", (unit or "").lower())  # 'l.f.' -> 'lf'
    u = re.sub(r"[^a-z0-9 ]+", " ", u)
    u = re.sub(r"\s+", " ", u).strip()
    return _UNIT_CANON.get(u, u)


def parse_number(text: Any) -> float | None:
    """'$1,234.50' -> 1234.5, '(12)' -> -12.0; markers such as 'Excl' or '-' and text give None."""
    if text is None:
        return None
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return float(text)
    s = str(text).strip().replace("−", "-")
    if not s or _NOT_PRICE_WORDS.match(s):
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = re.sub(r"[$€£\s,]|USD|EUR|GBP", "", s.strip("()"), flags=re.I)
    if not re.fullmatch(r"-?\d+(\.\d+)?", s):
        return None
    v = float(s)
    return -v if neg else v


def _norm_header(cell: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9#]+", " ", str(cell or "").lower())).strip()


def map_header(row: list[Any]) -> dict[str, int] | None:
    """Column index per field when the row looks like a price-table header (needs description and a price column)."""
    cols: dict[str, int] = {}
    for i, cell in enumerate(row):
        h = _norm_header(cell)
        if not h:
            continue
        for fld, syns in _HEADER_SYNONYMS.items():
            if fld not in cols and h in syns:
                cols[fld] = i
                break
        else:
            for fld in ("unit_price", "extended", "qty", "description"):
                if fld not in cols and any(h.startswith(s + " ") or h.endswith(" " + s) for s in _HEADER_SYNONYMS[fld]):
                    cols[fld] = i
                    break
    if "description" not in cols and "line_no" in cols and len(cols) >= 3:
        cols["description"] = cols.pop("line_no")  # a lone 'Item' column holding the description
    if "description" in cols and ("extended" in cols or "unit_price" in cols) and len(cols) >= 3:
        return cols
    return None


def _row_bidder(row: list[str], cols: dict[str, int], default: str) -> str:
    i = cols.get("bidder")
    v = str(row[i]).strip() if i is not None and i < len(row) and row[i] is not None else ""
    return v or default


@dataclass
class Grid:
    """A table as rows of strings with the place it came from."""

    rows: list[list[str]]
    page: int | None = None
    sheet: str | None = None
    row_numbers: list[int] | None = None  # 1-based data-row number per grid row (xlsx), header excluded by ingest rule
    bidder: str | None = None             # bidder named just above the table (PDF) or on its sheet (XLSX), if any


_ALT_LINE = re.compile(r"^\W*(?:add(?:itive)?[\s-]+|deduct(?:ive)?[\s-]+)?(?:alternate|alt\b\.?|option)\s*(?:no\.?|#)?\s*[a-z0-9]{1,2}\b|"
                       r"^\W*(?:optional|add[\s-]alt)", re.I)


@dataclass
class LineRec:
    """One price line of one bid, with its locator and a verbatim quote."""

    bidder: str
    line_no: str
    description: str
    qty: float | None = None
    unit: str | None = None
    unit_price: float | None = None
    extended: float | None = None
    price_text: str | None = None
    locator: dict = field(default_factory=dict)
    quote: str = ""

    @property
    def is_alternate(self) -> bool:
        """True for lines printed as alternates or options ('Alternate 1: ...'): not part of the base price."""
        return bool(_ALT_LINE.match(self.description))

    @property
    def amount(self) -> float | None:
        """Governing amount: quantity x unit price when both exist (unit prices govern), else the extended price."""
        if self.qty is not None and self.unit_price is not None:
            return round(self.qty * self.unit_price, 2)
        return self.extended

    @property
    def stated(self) -> float | None:
        """Amount as the bid states it: the extended price, else quantity x unit price."""
        if self.extended is not None:
            return self.extended
        return self.amount


@dataclass
class TotalRec:
    """A stated bid total."""

    value: float
    locator: dict
    quote: str


@dataclass
class ParsedBid:
    """Everything the parser found in one bid document."""

    bidder: str
    lines: list[LineRec] = field(default_factory=list)
    stated_total: TotalRec | None = None
    unreadable_pages: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class MathErr:
    """One finding of the checks."""

    bidder: str
    line_no: str | None
    kind: str
    expected: float | None
    found: float | None
    locator: dict
    quote: str
    note: str = ""


def _cell(row: list[str], cols: dict[str, int], name: str) -> str:
    i = cols.get(name)
    return str(row[i]).strip() if i is not None and i < len(row) and row[i] is not None else ""


class WideTableError(Exception):
    """A table with several bidders side by side whose bidder names cannot be found."""


def _price_fields(row: list[Any]) -> list[tuple[int, str, str]]:
    """(column, field, name prefix) for every unit-price or extended-price header cell of a row. A header such as
    'Acme Unit Price' gives the prefix 'Acme'."""
    out = []
    for i, cell in enumerate(row):
        h = _norm_header(cell)
        raw = re.sub(r"\s+", " ", str(cell or "")).strip()
        exact = [f for f in ("unit_price", "extended") if h in _HEADER_SYNONYMS[f]]
        if exact:
            out.append((i, exact[0], ""))
            continue
        best: tuple[int, str] | None = None  # longest header phrase the cell ends with ('Acme Unit Price')
        for fld in ("unit_price", "extended"):
            for syn in _HEADER_SYNONYMS[fld]:
                if len(syn) >= 8 and h.endswith(" " + syn) and (best is None or len(syn) > best[0]):
                    best = (len(syn), fld)
        if best:
            syn_len = best[0]
            out.append((i, best[1], raw[: max(0, len(raw) - syn_len)].strip(" -:_(")))
    return out


def wide_groups(grid: Grid, header_idx: int) -> list[dict]:
    """Bidder column groups of a wide bid tab: [{'name', 'unit_price', 'extended'}] when the header repeats the
    price columns (two or more groups), else []. Names come from the header prefix ('<Name> Unit Price') or the
    nearest filled cell above (merged cells are read from the left). Raises WideTableError if a name is missing."""
    fields = _price_fields(grid.rows[header_idx])
    groups: list[dict] = []
    for col, fld, prefix in fields:
        if not groups or fld in groups[-1] or (prefix and groups[-1].get("prefix") and prefix != groups[-1]["prefix"]):
            groups.append({"prefix": prefix})
        groups[-1][fld] = col
        groups[-1]["prefix"] = groups[-1].get("prefix") or prefix
    if len(groups) < 2 or len({frozenset(k for k in g if k != "prefix") for g in groups}) != 1:
        return []  # not a repeated per-bidder layout (for example 'Amount' and 'Total' side by side)
    for g in groups:
        name = g["prefix"]
        cols = [g[f] for f in ("unit_price", "extended") if f in g]
        if not name:
            for r in range(header_idx - 1, -1, -1):
                row = grid.rows[r]
                for c in cols:
                    cand = ""
                    j = c
                    while j >= 0 and not cand:  # merged name cells: look left until a filled cell
                        cand = re.sub(r"\s+", " ", str(row[j] if j < len(row) and row[j] is not None else "")).strip()
                        if cand and (j != c and j in {x for gg in groups for x in (gg.get("unit_price"), gg.get("extended"))}
                                     and j not in cols):
                            cand = ""  # that cell belongs to another group's own column
                        j -= 1
                    if cand and not _norm_header(cand) in sum(_HEADER_SYNONYMS.values(), ()):
                        name = cand
                        break
                if name:
                    break
        if not name:
            raise WideTableError("bidder names not found above or in the price headers of a table with several price groups")
        g["name"] = name
    names = [g["name"] for g in groups]
    if len(set(map(normalize_name, names))) != len(names):
        raise WideTableError("bidder names in a table with several price groups are not distinct")
    return groups


def normalize_name(s: str) -> str:
    """Lower-case name with collapsed whitespace."""
    return re.sub(r"\s+", " ", s or "").strip().lower()


def parse_grid(grid: Grid, bidder: str, carry: dict[str, int] | None = None
               ) -> tuple[list[LineRec], TotalRec | None, dict[str, int] | None, dict[str, TotalRec]]:
    """Parse one grid into (lines, stated total, header map, totals by bidder for bid tabs). `carry` is the previous
    header map (continuation pages). A wide tab (price columns repeated per bidder) gives lines for each bidder;
    raises WideTableError when its bidder names cannot be found."""
    cols = None
    start = 0
    for i, row in enumerate(grid.rows[:8]):
        cols = map_header(row)
        if cols:
            start = i + 1
            break
    carried = False
    if cols is None:
        cols, carried = carry, carry is not None
    if cols is None:
        return [], None, None, {}
    header_row = grid.rows[start - 1] if start else []
    groups = wide_groups(grid, start - 1) if start else (cols.get("_wide") or [])  # type: ignore[assignment]
    if groups and not header_row:
        header_row = [""] * max(len(r) for r in grid.rows)
    if groups:
        lines: list[LineRec] = []
        totals_by: dict[str, TotalRec] = {}
        price_cols = {g[f] for g in groups for f in ("unit_price", "extended") if f in g}
        for g in groups:
            gcols = {k: v for k, v in cols.items() if k not in ("unit_price", "extended", "_wide")}
            gcols.update({f: g[f] for f in ("unit_price", "extended") if f in g})
            # the quote is the bidder's own price cells (contiguous in the row, so it is verbatim in the page or row)
            keep = set(range(min(g[f] for f in ("unit_price", "extended") if f in g),
                              max(g[f] for f in ("unit_price", "extended") if f in g) + 1))
            ls, tot, _, _ = _parse_rows(grid, start, gcols, g["name"], False, header_row, keep)
            lines += ls
            if tot is not None:
                totals_by[g["name"]] = tot
        return lines, None, {**cols, "_wide": groups}, totals_by  # type: ignore[dict-item]
    ls, total, _, totals_by = _parse_rows(grid, start, cols, bidder, carried, header_row, None)
    return ls, total, cols, totals_by


def _parse_rows(grid: Grid, start: int, cols: dict[str, int], bidder: str, carried: bool, header_row: list,
                keep: set[int] | None) -> tuple[list[LineRec], TotalRec | None, dict[str, int], dict[str, TotalRec]]:
    """The row loop of parse_grid; `keep` limits the cells used in quotes (one bidder of a wide tab)."""
    lines: list[LineRec] = []
    total: TotalRec | None = None
    totals_by: dict[str, TotalRec] = {}
    for gi in range(start, len(grid.rows)):
        row = [("" if c is None else str(c)) for c in grid.rows[gi]]
        if not any(c.strip() for c in row):
            continue
        desc = re.sub(r"\s+", " ", _cell(row, cols, "description")).strip()
        qty_text = _cell(row, cols, "qty")
        qty, up = parse_number(qty_text), parse_number(_cell(row, cols, "unit_price"))
        unit_text = _cell(row, cols, "unit")
        m_qu = re.fullmatch(r"([\d,]+(?:\.\d+)?)\s*([A-Za-z][A-Za-z. ]{0,14})", qty_text)
        if qty is None and m_qu and not unit_text:  # 'Qty/Unit' printed in one cell, e.g. '12 EA'
            qty, unit_text = parse_number(m_qu.group(1)), m_qu.group(2).strip()
        ext_text, up_text = _cell(row, cols, "extended"), _cell(row, cols, "unit_price")
        ext = parse_number(ext_text)
        used = [i for i in range(len(row)) if keep is None or i in keep]
        quote = " ".join(re.sub(r"\s+", " ", row[i]).strip() for i in used if row[i].strip())
        loc: dict = {}
        if grid.page is not None:
            loc["page"] = grid.page
        if grid.sheet is not None:
            loc["sheet"] = grid.sheet
        if grid.row_numbers is not None:
            loc["row"] = grid.row_numbers[gi]
            hdr = [str(h).strip() for h in grid.rows[0]]  # the engine's reader names cells by the sheet's first row
            quote = " | ".join(f"{(hdr[i] if i < len(hdr) and hdr[i] else f'col{i + 1}')}: {row[i].strip()}"
                               for i in used if row[i].strip())
        if _SUBTOTAL_ROW.search(desc):
            continue
        if _TOTAL_ROW.match(desc) and qty is None and up is None:
            val = ext if ext is not None else parse_number(_cell(row, cols, "unit_price"))
            if val is not None and not _TOTAL_PARTIAL.search(desc):
                if total is None or _TOTAL_STRONG.search(desc) or not _TOTAL_STRONG.search(total.quote):
                    total = TotalRec(val, loc, quote)
                if "bidder" in cols:
                    totals_by[_row_bidder(row, cols, bidder)] = total
            continue
        if not desc or (qty is None and up is None and ext is None and not (ext_text or up_text)):
            continue  # a section heading or an empty row
        if carried and qty is None and up is None and ext is None:
            continue  # a continuation page must show numbers
        line_no = _cell(row, cols, "line_no") or str(len(lines) + 1)
        lines.append(LineRec(bidder=_row_bidder(row, cols, bidder), line_no=line_no, description=desc, qty=qty,
                             unit=unit_text or None, unit_price=up, extended=ext,
                             price_text=(ext_text or up_text) if ext is None and up is None else None,
                             locator=loc, quote=quote))
    return lines, total, cols, totals_by


def parse_grids(grids: Iterable[Grid], bidder: str) -> list[ParsedBid]:
    """Parse all grids of one bid file (a header repeats or carries over between pages). A table with a bidder column
    (a bid tab) gives one ParsedBid per bidder, in order of first appearance; otherwise one ParsedBid."""
    lines_all: list[LineRec] = []
    totals_all: dict[str, TotalRec] = {}
    carry = None
    for g in grids:
        eff = g.bidder or bidder
        try:
            lines, total, carry, tb = parse_grid(g, eff, carry)
        except WideTableError as e:
            return [ParsedBid(bidder=bidder, warnings=[f"wide table: {e}"])]
        lines_all += lines
        totals_all.update(tb)
        if total is not None and not tb:
            totals_all[eff] = total
    names = list(dict.fromkeys(ln.bidder for ln in lines_all)) or [bidder]
    out = []
    for n in names:
        pb = ParsedBid(bidder=n, lines=[ln for ln in lines_all if ln.bidder == n])
        pb.stated_total = totals_all.get(n)
        out.append(pb)
    return out


# ------------------------------------------------------------------ readers

def grids_from_pdf(path: str | Path) -> tuple[list[Grid], list[int], list[str]]:
    """Tables per page via pdfplumber. Returns (grids, pages with no extractable text, page texts)."""
    import pdfplumber

    grids: list[Grid] = []
    blank: list[int] = []
    texts: list[str] = []
    with pdfplumber.open(str(path)) as pdf:
        for n, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            texts.append(text)
            if len(re.sub(r"\W", "", text)) < 40 and (page.images or not text.strip()):
                blank.append(n)
            found = page.find_tables()
            if not found:
                try:
                    found = page.find_tables({"vertical_strategy": "text", "horizontal_strategy": "text"})
                except Exception:  # noqa: BLE001 (pdfplumber raises assorted errors on odd pages)
                    found = []
            prev_bottom = 0.0
            for t in sorted(found, key=lambda t: t.bbox[1]):
                band = ""
                if t.bbox[1] - prev_bottom > 4:
                    try:
                        band = page.crop((0, prev_bottom, page.width, t.bbox[1])).extract_text() or ""
                    except Exception:  # noqa: BLE001
                        band = ""
                prev_bottom = t.bbox[3]
                grids.append(Grid([[c or "" for c in r] for r in t.extract()], page=n, bidder=find_bidder(band)))
    return grids, blank, texts


def grids_from_csv(path: str | Path) -> list[Grid]:
    """A CSV as one grid; row numbers follow the engine's ingest rule (data rows from 1, header excluded)."""
    import csv

    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = [r for r in csv.reader(fh)]
    return [Grid(rows, row_numbers=list(range(0, len(rows))))] if rows else []


def grids_from_xlsx(path: str | Path) -> list[Grid]:
    """One grid per sheet. Row numbers follow the engine's ingest rule (first row with 2+ filled cells is the header;
    data rows count from 1 after it, blank rows included)."""
    import openpyxl

    wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
    grids = []
    for ws in wb.worksheets:
        rows = [["" if c is None else str(c) for c in r] for r in ws.iter_rows(values_only=True)]
        hdr = next((i for i, r in enumerate(rows) if sum(1 for c in r if c.strip()) >= 2), None)
        if hdr is None:
            continue
        body = rows[hdr:]
        grids.append(Grid(body, sheet=ws.title, row_numbers=[0] + list(range(1, len(body)))))
    priced = [g for g in grids if any(map_header(r) for r in g.rows[:6])]
    if len(priced) >= 2:  # one price sheet per bidder: the sheet's own label, else the sheet name
        for g in priced:
            g.bidder = find_bidder("\n".join(" | ".join(r) for r in g.rows[:12])) or g.sheet
    return grids


_BIDDER_PATTERNS = (
    r"(?:^|\n|\|)\s*(?:bidder|bidder name|company|submitted by|proposal from|bid from|contractor|supplier|vendor)\s*[:\-]\s*([^\n|]{3,80})",
    r"(?:^|\n|\|)\s*(?:bid proposal|proposal|bid|quotation|quote|tender)\s*[:\-–]\s*([^\n|]{3,80})",
)


def find_bidder(text: str) -> str | None:
    """Bidder name from a labelled line such as 'Bidder: X' or a 'Bid Proposal - X' title; None if not found."""
    for pat in _BIDDER_PATTERNS:
        m = re.search(pat, text, re.I)
        if m:
            name = re.sub(r"\s+", " ", m.group(1)).strip(" .,:;-")
            if name:
                return name
    return None


def parse_bid_file(path: str | Path, fallback_bidder: str | None = None) -> list[ParsedBid]:
    """Parse one bid file (PDF, XLSX or CSV) into price lines: one ParsedBid per bidder found (a bid tab has several).
    Never raises for unreadable content: the result carries `warnings` and `unreadable_pages`."""
    p = Path(path)
    suffix = p.suffix.lower()
    blank: list[int] = []
    if suffix == ".pdf":
        grids, blank, texts = grids_from_pdf(p)
        bidder = find_bidder("\n".join(texts)) or fallback_bidder or p.stem
    elif suffix in (".xlsx", ".xlsm", ".csv"):
        grids = grids_from_xlsx(p) if suffix != ".csv" else grids_from_csv(p)
        flat = "\n".join(" | ".join(r) for g in grids for r in g.rows[:40])
        bidder = find_bidder(flat) or fallback_bidder or p.stem
    else:
        return [ParsedBid(bidder=fallback_bidder or p.stem, warnings=[f"unsupported file type {suffix}"])]
    parsed = parse_grids(grids, bidder)
    for pb in parsed:
        pb.unreadable_pages = blank
        if not pb.lines and not pb.warnings:
            pb.warnings.append("no price table could be read")
    return parsed


# ------------------------------------------------------------------ checks

def check_extensions(lines: Iterable[LineRec]) -> list[MathErr]:
    """Extension errors: qty x unit price against the stated extended price."""
    out = []
    for ln in lines:
        if ln.qty is None or ln.unit_price is None or ln.extended is None:
            continue
        expected = round(ln.qty * ln.unit_price, 2)
        if abs(expected - ln.extended) > TOL:
            out.append(MathErr(ln.bidder, ln.line_no, "extension", expected, ln.extended, ln.locator, ln.quote))
    return out


def check_sum(bid: ParsedBid) -> list[MathErr]:
    """Sum error: the stated bid total against the sum of the stated line amounts.

    Lines marked 'Excluded' and the like carry no amount and are skipped. Alternate lines count only if the stated
    total includes them: an error is reported only when the total matches neither sum."""
    if bid.stated_total is None:
        return []
    priced = [ln for ln in bid.lines if ln.stated is not None]
    if not priced:
        return []
    base = round(sum(ln.stated for ln in priced if not ln.is_alternate), 2)
    with_alt = round(sum(ln.stated for ln in priced), 2)
    if min(abs(base - bid.stated_total.value), abs(with_alt - bid.stated_total.value)) > TOL:
        return [MathErr(bid.bidder, None, "sum", base, bid.stated_total.value, bid.stated_total.locator,
                        bid.stated_total.quote)]
    return []


def group_lines(bids: list[ParsedBid]) -> list[list[LineRec]]:
    """Group comparable lines across bidders: same line number and similar description, else similar description."""
    groups: list[list[LineRec]] = []
    for bid in bids:
        for ln in bid.lines:
            best, best_score = None, 0.0
            for g in groups:
                if any(x.bidder == ln.bidder for x in g):
                    continue
                score = max(fuzz.token_set_ratio(ln.description.lower(), x.description.lower()) for x in g)
                same_no = any(x.line_no == ln.line_no for x in g)
                if (same_no and score >= 55) or score >= 85:
                    if score > best_score:
                        best, best_score = g, score
            if best is not None:
                best.append(ln)
            else:
                groups.append([ln])
    return groups


def check_group(group: list[LineRec]) -> tuple[list[MathErr], list[MathErr]]:
    """(unit_mismatch errors, outlier errors) for lines that stand for the same item from different bidders."""
    mism: list[MathErr] = []
    outl: list[MathErr] = []
    if len(group) < 2:
        return mism, outl
    mismatched: set[str] = set()
    for ln in group:
        others = [norm_unit(o.unit) for o in group if o.bidder != ln.bidder and o.unit]
        if ln.unit and others and len(set(others)) == 1 and norm_unit(ln.unit) != others[0]:
            mism.append(MathErr(ln.bidder, ln.line_no, "unit_mismatch", None, None, ln.locator, ln.quote,
                                f"unit {ln.unit!r} against {others[0]!r} used by the other bidders"))
            mismatched.add(ln.bidder)
    for ln in group:
        if ln.unit_price is None or ln.unit_price <= 0 or ln.bidder in mismatched:
            continue
        others = [o.unit_price for o in group if o.bidder != ln.bidder and o.unit_price and o.bidder not in mismatched]
        if len(others) < 2:
            continue
        med = median(others)
        if ln.unit_price > HIGH * med or ln.unit_price < LOW * med:
            outl.append(MathErr(ln.bidder, ln.line_no, "outlier", round(med, 2), ln.unit_price, ln.locator, ln.quote,
                                f"median of {len(others)} other bidders' unit prices"))
    return mism, outl


def check_bid_lines(bids: list[ParsedBid], groups: list[list[LineRec]] | None = None) -> list[MathErr]:
    """All checks over the bids: extension, sum, unit_mismatch, outlier and unbalanced.

    `groups` (lines that stand for the same item) default to `group_lines(bids)`; bid_leveling passes the groups it
    got from mapping lines to scope items."""
    errors: list[MathErr] = []
    for b in bids:
        errors += check_extensions(b.lines)
        errors += check_sum(b)
    outliers: list[MathErr] = []
    for g in (group_lines(bids) if groups is None else groups):
        mism, outl = check_group(g)
        errors += mism
        outliers += outl
    totals = {b.bidder: _bid_total(b) for b in bids}
    qty = {(ln.bidder, ln.line_no): ln.qty or 1.0 for b in bids for ln in b.lines}
    for e in outliers:
        if e.found is not None and e.expected is not None and e.found > HIGH * e.expected:
            others = [t for k, t in totals.items() if k != e.bidder and t is not None]
            lows = [o for o in outliers if o.bidder == e.bidder and o.found < LOW * o.expected]
            excess = (e.found - e.expected) * qty[(e.bidder, e.line_no)]
            deficit = sum((o.expected - o.found) * qty[(o.bidder, o.line_no)] for o in lows)
            if (lows and others and totals[e.bidder] is not None and totals[e.bidder] <= median(others)
                    and deficit >= 0.5 * excess):
                e = MathErr(e.bidder, e.line_no, "unbalanced", e.expected, e.found, e.locator, e.quote,
                            "unit price far above the others, offset by prices far below elsewhere, with the bid "
                            "total not above the median")
        errors.append(e)
    return errors


def _bid_total(b: ParsedBid) -> float | None:
    amounts = [ln.amount for ln in b.lines if ln.amount is not None and not ln.is_alternate]
    return round(sum(amounts), 2) if amounts else None


def bid_total(b: ParsedBid) -> float | None:
    """Sum of governing line amounts (unit price x quantity; recomputed, not the stated total); None if no priced lines."""
    return _bid_total(b)
