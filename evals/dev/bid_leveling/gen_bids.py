"""Synthetic bid generator for the WP-A dev cases (#15, #16, #17, #19, #20). Answer key first, then render.

Everything is derived from one seeded plan (`make_plan`): the plan holds each bidder's treatment of each scope item,
prices, seeded statements and seeded math errors. `expected_*` functions compute the answer keys from the plan with
plain code of their own; `render_bid` writes the PDF or XLSX. `check_rendered` verifies that every seeded string
appears in the rendered text (plan 11.4 step 2). Dev seeds only (below 10000) and the dev name pool.

Synthetic documents carry the footer "Synthetic test document, Kaya hackathon". Item and package wording is generic
(no manufacturers or model numbers).
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

FOOTER = "Synthetic test document, Kaya hackathon"
ROOT = Path(__file__).resolve().parents[3]
NAMES_DEV = ROOT / "data" / "processed" / "fictional_names_dev.txt"

# (label used in prose, schedule description variants, unit, qty, base unit price)
CATALOGS: dict[str, list[tuple[str, list[str], str, int, float]]] = {
    "switchgear": [
        ("the low-voltage switchgear lineup", ["Low-voltage switchgear lineup, main-tie-main", "480 V switchgear lineup with main-tie-main arrangement"], "LS", 1, 218000.0),
        ("the feeder circuit breakers", ["Feeder circuit breakers, draw-out type", "Draw-out feeder breakers"], "EA", 12, 5200.0),
        ("ground-fault protection", ["Ground-fault protection on main breakers", "Main breaker ground-fault protection package"], "LS", 1, 9800.0),
        ("the metering and power monitoring package", ["Metering and power monitoring package", "Power monitoring and metering"], "LS", 1, 15400.0),
        ("the factory witness test", ["Factory witness test", "Witnessed factory acceptance test"], "LS", 1, 7400.0),
        ("seismic certification and anchorage", ["Seismic certification and anchorage", "Seismic qualification and anchor design"], "LS", 1, 8900.0),
        ("freight and delivery to site", ["Freight and delivery to site", "Delivery to site, unloading"], "LS", 1, 11800.0),
        ("field start-up and commissioning", ["Field start-up and commissioning", "Start-up and commissioning services"], "LS", 1, 16900.0),
        ("operator training", ["Operator training", "Owner operator training sessions"], "HR", 16, 185.0),
        ("the spare parts kit", ["Spare parts kit", "Recommended spare parts"], "LS", 1, 6400.0),
    ],
    "ups": [
        ("the UPS modules", ["Uninterruptible power supply modules, N+1", "UPS power modules, redundant"], "EA", 4, 61500.0),
        ("the battery cabinets", ["Battery cabinets, valve-regulated lead-acid", "VRLA battery cabinets"], "EA", 6, 23800.0),
        ("the static bypass cabinet", ["Static bypass cabinet", "Bypass cabinet with static switch"], "EA", 1, 28900.0),
        ("the maintenance bypass panel", ["Maintenance bypass panel", "Manual maintenance bypass"], "EA", 1, 14700.0),
        ("remote monitoring card and software", ["Remote monitoring card and software", "Network monitoring card"], "LS", 1, 5200.0),
        ("the factory witness test", ["Factory witness test", "Witnessed factory acceptance test"], "LS", 1, 6900.0),
        ("battery run-time test on site", ["On-site battery run-time test", "Site battery discharge test"], "LS", 1, 7800.0),
        ("freight and delivery to site", ["Freight and delivery to site", "Delivery to site, unloading"], "LS", 1, 12600.0),
        ("field start-up and commissioning", ["Field start-up and commissioning", "Start-up and commissioning services"], "LS", 1, 15800.0),
        ("operator training", ["Operator training", "Owner operator training sessions"], "HR", 12, 190.0),
        ("a two-year extended warranty", ["Two-year extended warranty", "Extended warranty, 24 months"], "LS", 1, 9600.0),
    ],
    "generator": [
        ("the diesel generator sets", ["Diesel generator set, standby rated", "Standby diesel generator sets"], "EA", 3, 386000.0),
        ("the paralleling switchgear", ["Paralleling switchgear", "Generator paralleling gear"], "LS", 1, 142000.0),
        ("the sub-base fuel tanks", ["Sub-base fuel tanks", "Integral sub-base diesel tanks"], "EA", 3, 21800.0),
        ("the sound attenuated enclosures", ["Sound attenuated enclosures", "Weatherproof sound enclosures"], "EA", 3, 33500.0),
        ("the load bank test", ["On-site load bank test", "Full-load bank testing"], "LS", 1, 12400.0),
        ("the remote annunciator panel", ["Remote annunciator panel", "Remote alarm annunciator"], "EA", 1, 4800.0),
        ("crane and rigging at site", ["Crane and rigging at site", "Offloading crane and rigging"], "LS", 1, 18600.0),
        ("freight and delivery to site", ["Freight and delivery to site", "Delivery to site, unloading"], "LS", 1, 24800.0),
        ("field start-up and commissioning", ["Field start-up and commissioning", "Start-up and commissioning services"], "LS", 1, 21500.0),
        ("operator training", ["Operator training", "Owner operator training sessions"], "HR", 16, 195.0),
    ],
}

PKG_NAME = {"switchgear": "Low-voltage switchgear", "ups": "Uninterruptible power supply", "generator": "Standby generator"}

EXCL_T = ["Please note that {x} is not included in our price.", "Our proposal excludes {x}.",
          "{X} has been left out of this proposal and is to be furnished by others.",
          "The price shown does not cover {x}."]
ALT_T = ["{X} is offered as an alternate and is not part of the base price.",
         "We have priced {x} as an alternate rather than in the base bid."]
COND = ["site access being available for a single continuous delivery", "the owner providing temporary power for testing",
        "final drawings being approved within ten working days of award", "the delivery date being held to one scheduled window"]
QUAL_T = ["The price for {x} is conditional on {c}.", "Pricing for {x} assumes {c}."]
GENERAL = [
    ("exclusion", "Sales and use taxes are excluded from the prices shown."),
    ("exclusion", "Overtime and premium-time labor are not included."),
    ("exclusion", "Permit and inspection fees are by others."),
    ("exclusion", "Performance and payment bonds are not included in the price."),
    ("condition", "Prices are subject to adjustment if the order is not released within the validity period."),
    ("assumption", "Our price assumes a single delivery to a site with paved access and an unloading area."),
    ("clarification", "For clarity, the unit prices shown are firm only for the quantities shown in the schedule."),
    ("assumption", "We have assumed that the owner will provide a concrete pad ready for installation."),
]
FILLER = [
    "{B} is pleased to submit this proposal for the {P} package and has priced it against the scope in the request.",
    "We have reviewed the request documents and the schedule and confirm our proposal responds to them.",
    "Our team has supplied similar packages for mission-critical facilities and will assign an experienced project manager.",
    "Submittals will follow our standard process and we will coordinate drawings with the engineer of record.",
    "We appreciate the opportunity and look forward to working with the project team.",
    "Please direct any questions about this proposal to our estimating desk.",
    "This proposal is submitted in good faith and supersedes any earlier informal pricing.",
    "Manufacturing and shipping will be coordinated with the schedule provided by the purchaser.",
    "Our quality program covers factory inspection of each assembly before shipment.",
    "We confirm that the proposal is based on the drawings and specification sections listed in the request.",
]
HEADERS = [
    ["Item", "Description", "Qty", "Unit", "Unit Price", "Extended"],
    ["Line", "Description of Work", "Quantity", "UOM", "Unit Cost", "Amount"],
    ["No.", "Scope Item", "Qty", "Unit", "Unit Price", "Total"],
    ["Ref", "Item Description", "Quantity", "Unit", "Rate", "Extended Price"],
]
TOTAL_LABELS = ["Total Bid", "Total", "Total Bid Price"]


def pool(seed: int, n: int) -> list[str]:
    """n fictional dev company names, deterministic."""
    names = [ln.strip() for ln in NAMES_DEV.read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    return random.Random(seed).sample(names, n)


def money(v: float) -> str:
    """12345.5 -> '12,345.50'."""
    return f"{v:,.2f}"


@dataclass
class Stmt:
    """A seeded statement in a bid letter."""

    type: str
    text: str
    contains: str
    item_key: str | None = None


@dataclass
class BidderPlan:
    """One bidder's seeded bid."""

    name: str
    fmt: str
    header: list[str]
    total_label: str
    status: dict[str, str] = field(default_factory=dict)         # item_key -> status
    unit_price: dict[str, float] = field(default_factory=dict)   # item_key -> unit price (priced rows only)
    unit: dict[str, str] = field(default_factory=dict)
    row_desc: dict[str, str] = field(default_factory=dict)
    shown_excluded_row: dict[str, bool] = field(default_factory=dict)  # excluded item still printed as a row
    stmts: list[Stmt] = field(default_factory=list)
    ext_error: dict[str, float] = field(default_factory=dict)    # item_key -> wrong extended value (seeded)
    total_error: float | None = None                              # stated total differs by this amount (seeded)
    unreadable: bool = False
    seeded_math: list[dict] = field(default_factory=list)        # answer-key entries for #17
    line_of: dict[str, str] = field(default_factory=dict)        # item_key -> printed line number (set by rows_for)


@dataclass
class Plan:
    """A package and its bids."""

    kind: str
    package_name: str
    scope: list[dict]                 # ItemRef dicts
    labels: dict[str, str]            # item_key -> prose label
    qty: dict[str, int]
    bidders: list[BidderPlan]
    pre_printed: bool = False         # every bidder prints the same schedule rows (bid form), for #17
    vendor_pool_seed: int = 0


def _key(kind: str, i: int, desc: str) -> str:
    import hashlib

    return f"{kind}-item{i + 1:02d}-" + hashlib.sha1(desc.encode()).hexdigest()[:6]


def make_plan(seed: int, kind: str, n_bidders: int, *, statements: bool = True, pre_printed: bool = False,
              trap_unreadable: bool = False, n_items: int | None = None) -> Plan:
    """Seeded plan. Each item keeps at least two priced bidders so a median plug always exists."""
    rng = random.Random(seed)
    cat = CATALOGS[kind][: n_items or len(CATALOGS[kind])]
    names = pool(seed, n_bidders)
    scope, labels, qty = [], {}, {}
    for i, (label, descs, unit, q, price) in enumerate(cat):
        k = _key(kind, i, descs[0])
        scope.append({"item_key": k, "description": descs[0], "qty": float(q)})
        labels[k], qty[k] = label, q
    bidders: list[BidderPlan] = []
    fmts = [("pdf", "xlsx")[(seed + i) % 2] for i in range(n_bidders)]
    rng.shuffle(fmts)
    for bi, name in enumerate(names):
        bidders.append(BidderPlan(name=name, fmt=fmts[bi], header=rng.choice(HEADERS),
                                  total_label=rng.choice(TOTAL_LABELS)))
    for bp in bidders:
        bp_factor = rng.uniform(0.93, 1.09)
        for i, (label, descs, unit, q, price) in enumerate(cat):
            k = scope[i]["item_key"]
            bp.unit_price[k] = round(price * bp_factor * rng.uniform(0.97, 1.03), 2)
            bp.unit[k] = unit
            bp.row_desc[k] = descs[0] if pre_printed else rng.choice(descs)
            roll = rng.random()
            if not statements or i < 2:  # the main equipment is always priced
                st = "included"
            elif roll < 0.68:
                st = "included"
            elif roll < 0.80:
                st = "excluded"
            elif roll < 0.88:
                st = "not_mentioned"
            elif roll < 0.95:
                st = "qualified"
            else:
                st = "alternate"
            bp.status[k] = st
    for sc in scope:  # keep >= 2 priced bidders per item
        k = sc["item_key"]
        priced = [b for b in bidders if b.status[k] in ("included", "qualified")]
        for b in rng.sample([b for b in bidders if b.status[k] not in ("included", "qualified")],
                            max(0, 2 - len(priced))):
            b.status[k] = "included"
    if statements:  # at least two bidders carry an exclusion and every bidder has some statement
        flagged = [b for b in bidders if any(s != "included" for s in b.status.values())]
        while len(flagged) < min(2, len(bidders)):
            b = rng.choice([x for x in bidders if x not in flagged])
            k = rng.choice([s["item_key"] for s in scope[3:]])
            if len([o for o in bidders if o.status[k] in ("included", "qualified") and o is not b]) >= 2:
                b.status[k] = "excluded"
                flagged.append(b)
        for bp in bidders:
            _write_statements(rng, bp, labels, scope)
    if trap_unreadable:
        pdfs = [b for b in bidders if b.fmt == "pdf"] or bidders
        victim = rng.choice(pdfs)
        victim.fmt = "pdf"
        victim.unreadable = True
    return Plan(kind=kind, package_name=PKG_NAME[kind], scope=scope, labels=labels, qty=qty, bidders=bidders,
                pre_printed=pre_printed, vendor_pool_seed=seed)


def _write_statements(rng: random.Random, bp: BidderPlan, labels: dict[str, str], scope: list[dict]) -> None:
    for sc in scope:
        k = sc["item_key"]
        x = labels[k]
        st = bp.status[k]
        if st == "excluded":
            t = rng.choice(EXCL_T)
            text = t.format(x=x, X=x[0].upper() + x[1:])
            bp.stmts.append(Stmt("exclusion", text, text.rstrip("."), k))
            bp.shown_excluded_row[k] = rng.random() < 0.5
        elif st == "alternate":
            t = rng.choice(ALT_T)
            text = t.format(x=x, X=x[0].upper() + x[1:])
            bp.stmts.append(Stmt("alternate", text, text.rstrip("."), k))
        elif st == "qualified":
            t = rng.choice(QUAL_T)
            c = rng.choice(COND)
            text = t.format(x=x, c=c)
            bp.stmts.append(Stmt("condition", text, text.rstrip("."), k))
    for typ, text in rng.sample(GENERAL, rng.randint(1, 3)):
        bp.stmts.append(Stmt(typ, text, text.rstrip("."), None))
    days = rng.choice([30, 45, 60, 90])
    text = f"This proposal is valid for {days} days from the bid date."
    bp.stmts.append(Stmt("validity", text, text.rstrip("."), None))
    rng.shuffle(bp.stmts)


# ------------------------------------------------------------------ rows and keys

def rows_for(plan: Plan, bp: BidderPlan) -> tuple[list[list[str]], float]:
    """Price-schedule rows (header first, total last) and the true governing total (qty x unit price)."""
    rows = [list(bp.header)]
    total = 0.0
    n = 0
    stated_sum = 0.0
    for sc in plan.scope:
        k = sc["item_key"]
        st = bp.status[k]
        q = plan.qty[k]
        if st in ("included", "qualified"):
            n += 1
            bp.line_of[k] = str(n)
            up = bp.unit_price[k]
            ext = round(q * up, 2)
            total += ext
            shown = bp.ext_error.get(k, ext)
            stated_sum += shown
            rows.append([str(n), bp.row_desc[k], str(q), bp.unit[k], money(up), money(shown)])
        elif st == "excluded" and (bp.shown_excluded_row.get(k) or plan.pre_printed):
            n += 1
            bp.line_of[k] = str(n)
            rows.append([str(n), bp.row_desc[k], str(q), bp.unit[k], "Excluded", "Excluded"])
        elif plan.pre_printed and st in ("not_mentioned", "alternate"):
            n += 1
            bp.line_of[k] = str(n)
            rows.append([str(n), bp.row_desc[k], str(q), bp.unit[k], "-", "-"])
    stated_total = round(stated_sum + (bp.total_error or 0.0), 2)
    rows.append(["", bp.total_label, "", "", "", money(stated_total)])
    return rows, round(total, 2)


def seed_math(plan: Plan, rng: random.Random, n_ext: int = 2, sum_error: bool = True, unit_mismatch: bool = True,
              outlier: str | None = "high", unbalanced: bool = False) -> list[dict]:
    """Seed arithmetic errors into a pre-printed, all-included plan; returns the answer-key `errors` entries.

    Needs 4 or more bidders for outliers (a median of at least two other bidders). Cells are distinct."""
    for b in plan.bidders:
        rows_for(plan, b)  # fills line_of
    items = [sc["item_key"] for sc in plan.scope]
    used: set[tuple[str, str]] = set()
    errors: list[dict] = []

    def pick(item_pool: list[str]) -> tuple[BidderPlan, str]:
        while True:
            b, k = rng.choice(plan.bidders), rng.choice(item_pool)
            if (b.name, k) not in used:
                used.add((b.name, k))
                return b, k

    def err(b: BidderPlan, k: str | None, kind: str) -> None:
        errors.append({"bidder": b.name, "line_no": b.line_of[k] if k else None, "kind": kind})

    for _ in range(n_ext):
        b, k = pick(items[1:])
        true_ext = round(plan.qty[k] * b.unit_price[k], 2)
        b.ext_error[k] = round(true_ext * rng.choice([1.1, 0.9, 1.25, 0.8]) + 1.0, 2)
        err(b, k, "extension")
    if unit_mismatch:
        b, k = pick(items[1:])
        b.unit[k] = rng.choice([u for u in ("LF", "SY", "TON") if u != b.unit[k]])
        err(b, k, "unit_mismatch")
    if outlier:
        b, k = pick(items[1:])
        b.unit_price[k] = round(b.unit_price[k] * (2.7 if outlier == "high" else 0.4), 2)
        err(b, k, "outlier")
    if unbalanced:
        b, k_low = pick([items[0]])
        k_high = next(k for k in items[1:] if (b.name, k) not in used)
        used.add((b.name, k_high))
        b.unit_price[k_low] = round(b.unit_price[k_low] * 0.45, 2)
        b.unit_price[k_high] = round(b.unit_price[k_high] * 2.6, 2)
        err(b, k_low, "outlier")
        err(b, k_high, "unbalanced")
        tot = {o.name: sum(round(plan.qty[i] * o.unit_price[i], 2) for i in items) for o in plan.bidders}
        others = [v for n, v in tot.items() if n != b.name]
        if tot[b.name] > median(others):
            raise AssertionError("unbalanced seed does not satisfy the rule (total above the others' median)")
    if sum_error:
        cand = [b for b in plan.bidders if b.total_error is None]
        b = rng.choice(cand)
        b.total_error = rng.choice([1250.0, -2400.0, 980.5])
        err(b, None, "sum")
    return errors


def expected_levels(plan: Plan, include_unreadable: bool = False) -> dict:
    """base_totals, leveled_totals (median plug rule) and the award, from the plan with independent code."""
    bidders = [b for b in plan.bidders if include_unreadable or not b.unreadable]
    base = {}
    price: dict[tuple[str, str], float] = {}
    for b in bidders:
        t = 0.0
        for sc in plan.scope:
            k = sc["item_key"]
            if b.status[k] in ("included", "qualified"):
                p = round(plan.qty[k] * b.unit_price[k], 2)
                price[(b.name, k)] = p
                t += p
        base[b.name] = round(t, 2)
    leveled = {}
    for b in bidders:
        add = 0.0
        for sc in plan.scope:
            k = sc["item_key"]
            if b.status[k] in ("excluded", "not_mentioned", "alternate"):
                others = [price[(o.name, k)] for o in bidders if o is not b and (o.name, k) in price]
                add += round(median(others), 2)
        leveled[b.name] = round(base[b.name] + add, 2)
    award = min(leveled, key=lambda n: (leveled[n], base[n], n))
    return {"base_totals": base, "leveled_totals": leveled, "award": award}


def expected_exclusions(plan: Plan) -> list[dict]:
    """The seeded statements as answer-key entries."""
    out = []
    for b in plan.bidders:
        for s in b.stmts:
            e = {"bidder": b.name, "text_contains": s.contains, "type": s.type}
            if s.item_key:
                e["item_key"] = s.item_key
            out.append(e)
    return out


def not_mentioned(plan: Plan) -> list[dict]:
    """Items a bidder silently omits."""
    return [{"bidder": b.name, "item_key": k} for b in plan.bidders for k, s in b.status.items() if s == "not_mentioned"]


# ------------------------------------------------------------------ rendering

def letter_paragraphs(plan: Plan, bp: BidderPlan, rng: random.Random) -> list[str]:
    """Cover letter paragraphs with the seeded statements buried among filler sentences."""
    filler = [f.format(B=bp.name, P=plan.package_name.lower()) for f in rng.sample(FILLER, 6)]
    stmts = [s.text for s in bp.stmts]
    sentences: list[str] = []
    fi = 0
    for s in stmts:
        for _ in range(rng.randint(1, 2)):
            if fi < len(filler):
                sentences.append(filler[fi])
                fi += 1
        sentences.append(s)
    sentences += filler[fi:]
    paras, i = [], 0
    while i < len(sentences):
        n = rng.randint(3, 5)
        paras.append(" ".join(sentences[i:i + n]))
        i += n
    return paras


def render_bid(plan: Plan, bp: BidderPlan, out_dir: Path, rng: random.Random, stem: str) -> Path:
    """Write the bid as PDF or XLSX; returns the path."""
    rows, _ = rows_for(plan, bp)
    paras = letter_paragraphs(plan, bp, rng)
    out_dir.mkdir(parents=True, exist_ok=True)
    if bp.fmt == "xlsx":
        return _render_xlsx(out_dir / f"{stem}.xlsx", plan, bp, paras, rows)
    return _render_pdf(out_dir / f"{stem}.pdf", plan, bp, paras, rows)


def _render_xlsx(path: Path, plan: Plan, bp: BidderPlan, paras: list[str], rows: list[list[str]]) -> Path:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Letter"
    ws.append(["Bid letter", f"Bidder: {bp.name}"])
    ws.append(["Package", plan.package_name])
    for i, p in enumerate(paras, start=1):
        ws.append([f"Paragraph {i}", p])
    ws.append([])
    ws.append([FOOTER])
    ps = wb.create_sheet("Price Schedule")
    for r in rows:
        if r[0] == "" and r[1] == bp.total_label:
            ps.append(r[:5] + [float(r[5].replace(",", ""))])
        elif r[0] == bp.header[0]:
            ps.append(r)
        else:
            row = list(r)
            for j in (2, 4, 5):
                try:
                    row[j] = float(row[j].replace(",", ""))
                except ValueError:
                    pass
            ps.append(row)
    ps.append([])
    ps.append([FOOTER])
    wb.save(path)
    return path


def _render_pdf(path: Path, plan: Plan, bp: BidderPlan, paras: list[str], rows: list[list[str]]) -> Path:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    styles = getSampleStyleSheet()

    def footer(canvas, doc):  # noqa: ANN001
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.drawString(doc.leftMargin, 0.4 * 72, f"{FOOTER} - page {doc.page}")
        canvas.restoreState()

    flow = [Paragraph(escape(f"Bid Proposal - {bp.name}"), styles["Title"]),
            Paragraph(escape(f"Bidder: {bp.name}"), styles["BodyText"]),
            Paragraph(escape(f"Package: {plan.package_name}"), styles["BodyText"]), Spacer(1, 8)]
    flow += [Paragraph(escape(p), styles["BodyText"]) for p in paras]
    flow += [PageBreak(), Paragraph("Price Schedule", styles["Heading2"])]
    cells = [[Paragraph(escape(c), styles["BodyText"]) for c in r] for r in rows]
    t = Table(cells, repeatRows=1, colWidths=[36, 190, 44, 40, 70, 80])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    flow.append(t)
    doc = SimpleDocTemplate(str(path), pagesize=letter, title=f"Bid {bp.name}", author="Kaya hackathon (synthetic)",
                            invariant=1)
    doc.build(flow, onFirstPage=footer, onLaterPages=footer)
    if bp.unreadable:
        _blur_last_page(path)
    return path


def _blur_last_page(path: Path, all_pages: bool = False) -> None:
    """Replace the price-schedule page (or every page) by a low-resolution image of itself: the page has no text
    layer and the image cannot be read."""
    import pymupdf

    src = pymupdf.open(str(path))
    out = pymupdf.open()
    for i, page in enumerate(src):
        if i < len(src) - 1 and not all_pages:
            out.insert_pdf(src, from_page=i, to_page=i)
            continue
        pix = page.get_pixmap(dpi=9)
        newp = out.new_page(width=page.rect.width, height=page.rect.height)
        newp.insert_image(newp.rect, pixmap=pix)
    tmp = path.with_suffix(".tmp.pdf")
    out.save(str(tmp))
    out.close()
    src.close()
    tmp.replace(path)


def rendered_text(path: Path) -> str:
    """All text of a rendered bid, whitespace collapsed (for the seeded-string check)."""
    if path.suffix == ".pdf":
        import pymupdf

        text = " ".join(p.get_text("text") for p in pymupdf.open(str(path)))
    else:
        import openpyxl

        wb = openpyxl.load_workbook(str(path), data_only=True)
        text = " ".join(str(c) for ws in wb for r in ws.iter_rows(values_only=True) for c in r if c is not None)
    return re.sub(r"\s+", " ", text)


def check_rendered(plan: Plan, paths: dict[str, Path]) -> None:
    """Raise if any seeded statement is missing from its bid's rendered text (unless the bid is the unreadable trap)."""
    for b in plan.bidders:
        txt = rendered_text(paths[b.name]).lower()
        for s in b.stmts:
            if re.sub(r"\s+", " ", s.contains).lower() not in txt:
                raise AssertionError(f"seeded text missing from {paths[b.name].name}: {s.contains!r}")


def build_plan_docs(plan: Plan, docs_dir: Path, seed: int) -> dict[str, Path]:
    """Render all bids; file names are neutral (bid_A, bid_B, ...) and carry no case information."""
    rng = random.Random(seed + 7)
    paths = {}
    for i, b in enumerate(plan.bidders):
        paths[b.name] = render_bid(plan, b, docs_dir, rng, f"bid_{chr(ord('a') + i)}")
    check_rendered(plan, paths)
    return paths


# ------------------------------------------------------------------ bid_leveling Result for #19 / #20 inputs

def result_from_plan(plan: Plan, include_unreadable: bool = False, undecided: bool = False) -> dict:
    """A bid_leveling Result (as JSON) built from the plan with independent code: the input of #19 and #20.

    Unreadable bids are listed as bidders with null totals. `undecided` leaves the recommendation empty."""
    lv = expected_levels(plan)
    names = [b.name for b in plan.bidders]
    price = {(b.name, sc["item_key"]): round(plan.qty[sc["item_key"]] * b.unit_price[sc["item_key"]], 2)
             for b in plan.bidders if not b.unreadable for sc in plan.scope
             if b.status[sc["item_key"]] in ("included", "qualified")}
    matrix, adjustments = [], []
    for sc in plan.scope:
        k = sc["item_key"]
        cells = []
        for b in plan.bidders:
            if b.unreadable:
                continue
            cells.append({"bidder": b.name, "status": b.status[k], "price": price.get((b.name, k)),
                          "evidence_id": None})
            if b.status[k] in ("excluded", "not_mentioned", "alternate"):
                others = [price[(o.name, k)] for o in plan.bidders if o is not b and (o.name, k) in price]
                adjustments.append({"bidder": b.name, "item_key": k, "amount": round(median(others), 2),
                                    "basis": f"median of {len(others)} other bidder price(s) for this item; "
                                             f"item is {b.status[k]}"})
        matrix.append({"item_key": k, "cells": cells})
    exclusions = [{"bidder": b.name, "items": [{"type": s.type, "text": s.text, "affects": plan.labels.get(s.item_key or ""),
                                                "evidence_id": None} for s in b.stmts]}
                  for b in plan.bidders if not b.unreadable]
    readable = [b.name for b in plan.bidders if not b.unreadable]
    best = lv["award"]
    risks = [f"{b.name}: the price schedule is unreadable, so this bid could not be priced or leveled."
             for b in plan.bidders if b.unreadable]
    reasons = [] if undecided else [
        f"{best} has the lowest leveled total of {money(lv['leveled_totals'][best])} against a base total of "
        f"{money(lv['base_totals'][best])}."]
    return {"bidders": names, "matrix": matrix, "exclusions": exclusions, "math_errors": [], "adjustments": adjustments,
            "base_totals": [{"bidder": n, "total": lv["base_totals"].get(n)} for n in names],
            "leveled_totals": [{"bidder": n, "total": lv["leveled_totals"].get(n)} for n in names],
            "recommendation": {"bidder": None if undecided else best, "reasons": reasons, "risks": risks}}
