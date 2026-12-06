"""Shared helpers for the WP-HO1 builders (held-out cases). Never imported by repo code."""
from __future__ import annotations
import csv, json, os, random, re, shutil, hashlib
from pathlib import Path
import warnings; warnings.filterwarnings("ignore")

KAYA_HOME = Path(os.environ.get("KAYA_HOME", "/home/atul-boyal/Projects/KayaAIHackathon/kaya_hackathon"))
HELD = KAYA_HOME / "evals" / "heldout"
BUILD = HELD / "_build"
INPUTS = BUILD / "inputs"
PNGTEXT = BUILD / "pngtext"
RAW = KAYA_HOME / "data" / "raw"
FOOTER = "Synthetic test document, Kaya hackathon"
DATA_WT = INPUTS
ID = {"lead_time_predictor": ("lt", "lead_time_predictor"), "vendor_discovery": ("vd", None),
      "vendor_prequalification": ("vp", None), "product_equivalents_finder": ("pe", None),
      "bid_leveling": ("bl", None), "submittal_compliance": ("sc", None),
      "schedule_delivery_risk": ("sd", None), "expediting_tracker": ("et", None),
      "item_record_linker": ("il", None), "price_escalation_analyzer": ("pa", None)}
ABBR = {k: v[0] for k, v in ID.items()}
TRAP_BOTH = ["needs_review", "not_found"]

def rng(seed: int) -> random.Random:
    assert seed >= 10000
    return random.Random(seed)

# ---------- names ----------
def _read_lines(p: Path) -> list[str]:
    return [l.strip() for l in p.read_text().splitlines() if l.strip() and not l.startswith("#")] if p.exists() else []

def company_pool() -> list[str]:
    """Held-out fictional company names: WP-DATA pool if present, else the coined fallback (recorded)."""
    got = _read_lines(DATA_WT / "fictional_names_heldout.txt")
    if len(got) >= 80:
        return got
    return _read_lines(BUILD / "coined_companies.txt")

def people_pool() -> list[str]:
    got = _read_lines(DATA_WT / "fictional_people_heldout.txt")
    if len(got) >= 40:
        return got
    return _read_lines(BUILD / "coined_people.txt")

def names_source() -> str:
    return "WP-DATA fictional_names_heldout.txt (main 879f551)" if len(_read_lines(DATA_WT / "fictional_names_heldout.txt")) >= 80 else "coined fallback seed 10101 (rapidfuzz<80 vs raw lists)"

def pick(pool: list[str], r: random.Random, n: int) -> list[str]:
    return r.sample(pool, n)

def short(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "", name.split()[0]).lower()

def email_of(person: str, company: str) -> str:
    fn = person.split()[0].lower(); ln = person.split()[-1].lower()
    return f"{fn}.{ln}@{short(company)}-mail.example"

# ---------- writing ----------
def case_dir(spec: str, n: int) -> Path:
    d = HELD / spec / f"{ABBR[spec]}_ho_{n:03d}"
    if d.exists():
        shutil.rmtree(d)
    (d / "docs").mkdir(parents=True)
    return d

def write_case(spec: str, n: int, d: Path, kind: str, inp: dict, key: dict, prov: dict, notes: str, trap: bool = False, eval_env: dict | None = None):
    key = dict(key)
    if trap:
        key.setdefault("expected_status", TRAP_BOTH)
    else:
        key.setdefault("expected_status", "ok")
    case = {"case_id": f"{ABBR[spec]}_ho_{n:03d}", "specialist": spec, "split": "heldout", "kind": kind,
            "input": inp, "answer_key": key, "provenance": prov, "notes": notes}
    if eval_env:
        case["eval_env"] = eval_env
    case["trap"] = trap
    (d / "case.json").write_text(json.dumps(case, indent=1, ensure_ascii=False))
    if not any((d / "docs").iterdir()):
        (d / "docs").rmdir()

# ---------- documents ----------
def pdf(path: Path, story_fn, title: str = "", pagesize="letter", margins=54):
    from reportlab.lib.pagesizes import letter, A4
    from reportlab.platypus import SimpleDocTemplate
    ps = letter if pagesize == "letter" else A4
    def foot(c, doc):
        c.saveState(); c.setFont("Helvetica", 7.5); c.setFillGray(0.4)
        c.drawString(margins, 28, FOOTER); c.drawRightString(ps[0] - margins, 28, f"Page {doc.page}")
        c.restoreState()
    doc = SimpleDocTemplate(str(path), pagesize=ps, leftMargin=margins, rightMargin=margins, topMargin=margins, bottomMargin=48, title=title or path.stem)
    doc.build(story_fn(), onFirstPage=foot, onLaterPages=foot)

def styles():
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    s = getSampleStyleSheet()
    s.add(ParagraphStyle("Body9", parent=s["BodyText"], fontSize=9.5, leading=13))
    s.add(ParagraphStyle("Small", parent=s["BodyText"], fontSize=8, leading=10))
    s.add(ParagraphStyle("Mono", parent=s["BodyText"], fontName="Courier", fontSize=8.5, leading=11))
    return s

def esc(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def table(rows, col_widths=None, header=True, font=8.5, zebra=False, align_right_from=None):
    from reportlab.platypus import Table, TableStyle
    from reportlab.lib import colors
    t = Table(rows, colWidths=col_widths, repeatRows=1 if header else 0)
    st = [("FONT", (0, 0), (-1, -1), "Helvetica", font), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.black), ("LINEBELOW", (0, -1), (-1, -1), 0.4, colors.grey)]
    if header:
        st.append(("FONT", (0, 0), (-1, 0), "Helvetica-Bold", font))
    if zebra:
        for i in range(1, len(rows)):
            if i % 2 == 0:
                st.append(("BACKGROUND", (0, i), (-1, i), colors.Color(0.95, 0.95, 0.95)))
    if align_right_from is not None:
        st.append(("ALIGN", (align_right_from, 0), (-1, -1), "RIGHT"))
    t.setStyle(TableStyle(st))
    return t

def pdf_text(path: Path) -> str:
    import pymupdf
    d = pymupdf.open(str(path)); return "\n".join(p.get_text() for p in d)

def xlsx_text(path: Path) -> str:
    import openpyxl
    wb = openpyxl.load_workbook(str(path), data_only=False)
    out = []
    for ws in wb:
        out.append(ws.title)
        for row in ws.iter_rows(values_only=True):
            out.append(" ".join(str(c) for c in row if c is not None))
    return "\n".join(out)

def pdf_to_png(pdf_path: Path, png_path: Path, page: int = 0, zoom: float = 2.0, noise: bool = False, blur: bool = False):
    import pymupdf
    d = pymupdf.open(str(pdf_path)); pix = d[page].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
    pix.save(str(png_path))
    PNGTEXT.mkdir(parents=True, exist_ok=True)
    (PNGTEXT / (png_path.parent.parent.name + "__" + png_path.name + ".txt")).write_text(d[page].get_text())

def money(x: float) -> str:
    return f"${x:,.2f}"

def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]

SPEC_TEXT = None
def ufgs(section: str) -> dict:
    f = INPUTS / "ufgs_parsed" / (section.replace(" ", "_") + ".json")
    return json.loads(f.read_text())
