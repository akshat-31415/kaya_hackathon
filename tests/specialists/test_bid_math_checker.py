"""Offline tests for the bid price parser and arithmetic checks (core of #17, reused by #15 and #16)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.scorers import bid_math_checker as scorer
from kaya.specialists.bid_math_checker import core

CASES = Path(__file__).resolve().parents[2] / "evals" / "dev" / "bid_math_checker"

try:
    import kaya.engine.runner  # noqa: F401
    HAVE_ENGINE = True
except ImportError:
    HAVE_ENGINE = False
needs_engine = pytest.mark.skipif(not HAVE_ENGINE, reason="engine not merged yet")


def line(bidder, no, desc, qty, unit, up, ext=None, **kw):
    return core.LineRec(bidder, no, desc, qty, unit, up, ext if ext is not None else round(qty * up, 2), **kw)


def test_parse_number_and_units():
    assert core.parse_number("$1,234.50") == 1234.5
    assert core.parse_number("(12)") == -12.0
    assert core.parse_number("Excluded") is None and core.parse_number("-") is None and core.parse_number("") is None
    assert core.norm_unit("L.F.") == core.norm_unit("linear feet") == "linear foot"
    assert core.norm_unit("EA") == core.norm_unit("each")


def test_header_variants_and_total_row():
    grid = core.Grid([["No.", "Scope Item", "Qty", "Unit", "Unit Price", "Total"],
                      ["1", "Widget", "2", "EA", "10.00", "20.00"],
                      ["2", "Service", "1", "LS", "Excluded", "Excluded"],
                      ["", "Total Bid", "", "", "", "20.00"]], page=2)
    lines, total, cols, _ = core.parse_grid(grid, "Acme")
    assert [ln.line_no for ln in lines] == ["1", "2"]
    assert lines[1].price_text == "Excluded" and lines[1].amount is None
    assert total is not None and total.value == 20.0 and lines[0].locator == {"page": 2}


def test_extension_sum_checks():
    bid = core.ParsedBid("A", [line("A", "1", "x", 2, "EA", 10.0, 25.0), line("A", "2", "y", 1, "LS", 5.0)],
                         core.TotalRec(35.0, {"page": 1}, "Total 35.00"))
    errs = core.check_bid_lines([bid])
    kinds = {(e.kind, e.line_no): (e.expected, e.found) for e in errs}
    assert kinds[("extension", "1")] == (20.0, 25.0)
    assert kinds[("sum", None)] == (30.0, 35.0)  # stated total against the sum of stated extensions


def test_unit_price_governs_base_total():
    b = core.ParsedBid("A", [line("A", "1", "x", 2, "EA", 10.0, 25.0)])
    assert core.bid_total(b) == 20.0


def _bids(prices, units=None):
    out = []
    for i, p in enumerate(prices):
        u = (units or ["EA"] * len(prices))[i]
        out.append(core.ParsedBid(f"B{i}", [line(f"B{i}", "1", "Switch panel", 1, u, p)]))
    return out


def test_outlier_needs_two_other_bidders_and_uses_median_of_others():
    kinds = lambda bids: [e.kind for e in core.check_bid_lines(bids)]  # noqa: E731
    assert kinds(_bids([100, 105, 98, 260])) == ["outlier"]
    assert kinds(_bids([100, 105, 98, 195])) == []        # under 2x the median of the others
    assert kinds(_bids([100, 105, 98, 40])) == ["outlier"]  # under 0.5x
    assert kinds(_bids([100, 260])) == []                   # only one other bidder: no median


def test_unit_mismatch_skips_outlier():
    errs = core.check_bid_lines(_bids([100, 105, 98, 500], ["EA", "EA", "EA", "LF"]))
    assert [e.kind for e in errs] == ["unit_mismatch"]


def test_unbalanced_needs_offsetting_low_price_and_competitive_total():
    def bid(name, p1, p2):
        return core.ParsedBid(name, [line(name, "1", "Main equipment", 1, "LS", p1),
                                     line(name, "2", "Mobilization", 1, "LS", p2)])
    bids = [bid("A", 1000, 100), bid("B", 1010, 95), bid("C", 990, 105), bid("D", 400, 300)]
    kinds = {(e.bidder, e.line_no): e.kind for e in core.check_bid_lines(bids)}
    assert kinds == {("D", "1"): "outlier", ("D", "2"): "unbalanced"}


def test_find_bidder():
    assert core.find_bidder("Bid Proposal - Zed Works\nBidder: Zed Works\n") == "Zed Works"
    assert core.find_bidder("Bid letter | Bidder: Yarn Co") == "Yarn Co"
    assert core.find_bidder("nothing here") is None


def _load(case_id):
    d = CASES / case_id
    if not (d / "case.json").exists():
        pytest.skip("dev case not built")
    case = json.loads((d / "case.json").read_text())
    bids = [b for ref in case["input"]["bids"] for b in core.parse_bid_file(d / ref["path"])]
    return case, bids


def _env(errors, status="ok"):
    return {"status": status, "result": {"errors": errors}}


def _as_out(errs):
    return [{"bidder": e.bidder, "line_no": e.line_no, "kind": e.kind} for e in core.check_bid_lines(errs)]


def test_synthetic_dev_case_is_found_exactly():
    case, bids = _load("bm_dev_002")
    s = scorer.score(case, _env(_as_out(bids)))
    assert s["metrics"]["fp"] == 0 and s["primary"] == 1.0, s


def test_real_dev_case_finds_seeded_errors():
    case, bids = _load("bm_dev_001")
    s = scorer.score(case, _env(_as_out(bids)))
    assert s["metrics"]["fn"] == 0 and s["metrics"]["fp"] == 0, s
    assert s["metrics"]["ignored_unlisted_soft"] > 0  # genuine outliers in the real tab are not penalised


def test_trap_page_is_unreadable():
    case, bids = _load("bm_dev_003")
    blind = [b for b in bids if not b.lines]
    assert len(blind) == 1 and blind[0].unreadable_pages and "no price table could be read" in blind[0].warnings[0]


def test_scorer_rules():
    case = {"kind": "synthetic", "trap": False, "answer_key": {"expected_status": "ok",
            "errors": [{"bidder": "A Co", "line_no": "02", "kind": "extension"}]}}
    assert scorer.score(case, _env([{"bidder": "A Co", "line_no": "2", "kind": "extension"}]))["primary"] == 1.0
    assert scorer.score(case, _env([], status="needs_review"))["primary"] == 0.0
    both = scorer.score(case, _env([{"bidder": "A Co", "line_no": "2", "kind": "extension"},
                                    {"bidder": "A Co", "line_no": "5", "kind": "extension"}]))
    assert both["metrics"]["fp"] == 1 and both["primary"] == pytest.approx(2 / 3)
    trap = {"trap": True, "answer_key": {"expected_status": ["needs_review"]}}
    assert scorer.score(trap, _env([], status="needs_review"))["primary"] == 1.0
    assert scorer.score(trap, _env([], status="ok"))["primary"] == 0.0


# ---- engine-backed tests (skipped before the engine is merged); no model is called except the FakeLLM ----

def _run(case_id, state_dir):
    pytest.importorskip("kaya.engine.runner")
    from kaya.engine.runner import run_specialist

    case = json.loads((CASES / case_id / "case.json").read_text())
    env = run_specialist("bid_math_checker", case["input"], base_dir=CASES / case_id).model_dump(mode="json")
    return case, env


@needs_engine
def test_pipeline_synthetic_case_no_model_call(state_dir):
    case, env = _run("bm_dev_002", state_dir)
    assert env["status"] == "ok", (env["handoff"], env["warnings"])
    assert env["usage"]["llm_calls"] == 0
    assert all(e["verified"] for e in env["evidence"]), [e for e in env["evidence"] if not e["verified"]]
    assert all(e["evidence_id"] for e in env["result"]["errors"])
    assert scorer.score(case, env)["primary"] == 1.0
    assert all(f["evidence_ids"] for f in env["findings"])


@needs_engine
def test_pipeline_real_case_xlsx_bid_tab(state_dir):
    case, env = _run("bm_dev_001", state_dir)
    s = scorer.score(case, env)
    assert env["status"] == "ok" and s["metrics"]["fn"] == 0 and s["metrics"]["fp"] == 0, s
    assert all(e["verified"] for e in env["evidence"])


@needs_engine
def test_pipeline_trap_unreadable_price_page(state_dir):
    case, env = _run("bm_dev_003", state_dir)
    assert env["status"] == "needs_review" and env["handoff"]["question_for_human"]
    assert env["usage"]["llm_calls"] == 0
    assert scorer.score(case, env)["primary"] == 1.0


@needs_engine
def test_text_bid_uses_model_copy_then_python_checks(tmp_path, fake_llm, state_dir):
    pytest.importorskip("kaya.engine.runner")
    from kaya.engine.runner import run_specialist

    text = ("Bid from Orchid Supply Works. We offer the following prices for the package under our standard terms "
            "and confirm the quantities shown.\n"
            "Line 1: Panel board, qty 2, unit EA, unit price 100.00, extended 250.00\n"
            "Line 2: Cable, qty 10, unit LF, unit price 5.00, extended 50.00\n"
            "Total bid: 300.00\nThanks for the opportunity to bid.\n")
    f = tmp_path / "bid.txt"
    f.write_text(text)
    rows = [{"line_no": "1", "description": "Panel board", "qty": "2", "unit": "EA", "unit_price": "100.00",
             "extended": "250.00", "quote": "Line 1: Panel board, qty 2, unit EA, unit price 100.00, extended 250.00"},
            {"line_no": "2", "description": "Cable", "qty": "10", "unit": "LF", "unit_price": "5.00",
             "extended": "50.00", "quote": "Line 2: Cable, qty 10, unit LF, unit price 5.00, extended 50.00"},
            {"line_no": "3", "description": "Invented", "qty": "1", "unit": "EA", "unit_price": "9.00",
             "extended": "9.00", "quote": "Line 3: not in the document"}]
    fake_llm.add({"parsed": {"bidder": "Orchid Supply Works", "lines": rows, "stated_total": "300.00",
                             "total_quote": "Total bid: 300.00"}}, specialist="bid_math_checker", phase="final")
    env = run_specialist("bid_math_checker", {"bids": [{"path": str(f)}]}, base_dir=tmp_path).model_dump(mode="json")
    kinds = sorted((e["line_no"], e["kind"]) for e in env["result"]["errors"])
    assert kinds == [("1", "extension")]  # the stated total equals the sum of the stated extensions: no sum error
    assert any("dropped a price line" in w for w in env["warnings"])
    assert env["usage"]["llm_calls"] == 1


def _variant_pdf(path, rows, grid):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    st = getSampleStyleSheet()
    t = Table(rows)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey)] if grid
                          else [("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black)]))
    SimpleDocTemplate(str(path), pagesize=letter).build(
        [Paragraph("Bid Proposal - Orchid Works", st["Title"]), Paragraph("Bidder: Orchid Works", st["BodyText"]),
         Spacer(1, 10), t])


VARIANTS = {
    "no gridlines": ([["Item", "Description", "Qty", "Unit", "Unit Price", "Extended"],
                      ["1", "Switchgear lineup", "1", "LS", "218,000.00", "218,000.00"],
                      ["2", "Feeder breakers", "12", "EA", "5,200.00", "62,400.00"],
                      ["", "Total Bid", "", "", "", "280,400.00"]], False),
    "dollar signs and long total label": ([["Item #", "Description of Work", "Quantity", "UOM", "Unit Price (USD)",
                                            "Total (USD)"],
                                           ["1", "Switchgear lineup", "1", "LS", "$218,000.00", "$218,000.00"],
                                           ["2", "Feeder breakers", "12", "EA", "$5,200.00", "$62,400.00"],
                                           ["", "TOTAL BASE BID (USD)", "", "", "", "$280,400.00"]], True),
    "quantity and unit in one cell": ([["No.", "Description", "Qty/Unit", "Price", "Amount"],
                                       ["1", "Switchgear lineup", "1 LS", "218,000.00", "218,000.00"],
                                       ["2", "Feeder breakers", "12 EA", "5,200.00", "62,400.00"],
                                       ["", "Total", "", "", "280,400.00"]], True),
    "amounts only": ([["Item", "Description", "Amount"], ["1", "Switchgear lineup", "218,000.00"],
                      ["2", "Feeder breakers", "62,400.00"], ["", "Total", "280,400.00"]], True),
    "alternates total does not replace the bid total": ([["Item", "Description", "Amount"],
                                                         ["1", "Switchgear lineup", "280,400.00"],
                                                         ["", "Total Bid", "280,400.00"],
                                                         ["", "Total alternates", "5,000.00"]], True),
}


@pytest.mark.parametrize("name", list(VARIANTS))
def test_parser_handles_other_table_layouts(tmp_path, name):
    rows, grid = VARIANTS[name]
    f = tmp_path / "bid.pdf"
    _variant_pdf(f, rows, grid)
    (bid,) = core.parse_bid_file(f)
    assert bid.bidder == "Orchid Works" and core.bid_total(bid) == 280400.0
    assert bid.stated_total is not None and bid.stated_total.value == 280400.0
    assert core.check_bid_lines([bid]) == []


def test_pdf_with_one_table_per_bidder(tmp_path):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    st = getSampleStyleSheet()
    flow = []
    for name, up in (("Orchid Works", 100.0), ("Birch Supply", 120.0)):
        t = Table([["Item", "Description", "Qty", "Unit", "Unit Price", "Extended"],
                   ["1", "Panel", "2", "EA", f"{up:.2f}", f"{2 * up:.2f}"],
                   ["", "Total Bid", "", "", "", f"{2 * up:.2f}"]])
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey)]))
        flow += [Paragraph(f"Bidder: {name}", st["Heading3"]), t, Spacer(1, 18)]
    f = tmp_path / "tab.pdf"
    SimpleDocTemplate(str(f), pagesize=letter).build(flow)
    bids = core.parse_bid_file(f)
    assert [(b.bidder, core.bid_total(b), b.stated_total.value) for b in bids] == [("Orchid Works", 200.0, 200.0),
                                                                                  ("Birch Supply", 240.0, 240.0)]


def test_xlsx_with_one_sheet_per_bidder(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)
    for name, up in (("Orchid Works", 100.0), ("Birch Supply", 120.0)):
        ws = wb.create_sheet(name[:31])
        ws.append(["Item", "Description", "Qty", "Unit", "Unit Price", "Extended"])
        ws.append([1, "Panel", 2, "EA", up, 2 * up])
        ws.append(["", "Total", None, None, None, 2 * up])
    f = tmp_path / "tab.xlsx"
    wb.save(f)
    bids = core.parse_bid_file(f)
    assert [(b.bidder, core.bid_total(b), b.lines[0].locator) for b in bids] == [
        ("Orchid Works", 200.0, {"sheet": "Orchid Works", "row": 1}),
        ("Birch Supply", 240.0, {"sheet": "Birch Supply", "row": 1})]


def test_sum_check_skips_excluded_rows_and_alternates():
    base = [line("A", "1", "Panel", 2, "EA", 10.0), core.LineRec("A", "2", "Cable", 1.0, "LS", None, None, "Excluded")]
    ok = core.ParsedBid("A", base, core.TotalRec(20.0, {}, "Total 20.00"))
    assert core.check_sum(ok) == []
    wrong = core.ParsedBid("A", base, core.TotalRec(25.0, {"page": 1}, "Total 25.00"))
    (err,) = core.check_sum(wrong)
    assert (err.kind, err.expected, err.found) == ("sum", 20.0, 25.0)
    alt = base + [line("A", "3", "Alternate 1: extra panel", 1, "EA", 7.0)]
    assert core.bid_total(core.ParsedBid("A", alt)) == 20.0  # alternates are not part of the base price
    assert core.check_sum(core.ParsedBid("A", alt, core.TotalRec(20.0, {}, "t"))) == []
    assert core.check_sum(core.ParsedBid("A", alt, core.TotalRec(27.0, {}, "t"))) == []  # total includes the alternate
    assert core.check_sum(core.ParsedBid("A", alt, core.TotalRec(30.0, {}, "t")))


@needs_engine
def test_pipeline_with_lines_input_cites_the_input_lines(state_dir):
    from kaya.engine.runner import run_specialist

    lines = [{"bidder": b, "line_no": "1", "description": "Panel", "qty": 2, "unit": "EA", "unit_price": p,
              "extended": e} for b, p, e in (("Orchid Works", 10.0, 25.0), ("Birch Supply", 11.0, 22.0),
                                             ("Cedar Co", 10.5, 21.0), ("Dune Ltd", 40.0, 80.0))]
    env = run_specialist("bid_math_checker", {"lines": lines}).model_dump(mode="json")
    kinds = sorted((e["bidder"], e["kind"]) for e in env["result"]["errors"])
    assert kinds == [("Dune Ltd", "outlier"), ("Orchid Works", "extension")]
    assert env["status"] == "ok" and env["evidence"] and all(e["verified"] for e in env["evidence"])
    assert env["usage"]["llm_calls"] == 0


WIDE_ROWS = [["", "", "", "", "Orchid Works", "", "Birch Supply", "", "Cedar Co", ""],
             ["Item", "Description", "Qty", "Unit", "Unit Price", "Amount", "Unit Price", "Amount", "Unit Price", "Amount"],
             ["1", "Panel", "2", "EA", "10.00", "20.00", "11.00", "22.00", "10.50", "21.00"],
             ["2", "Cable", "100", "LF", "1.00", "100.00", "1.10", "110.00", "9.00", "905.00"],
             ["", "Total Bid", "", "", "", "120.00", "", "132.00", "", "926.00"]]


def _wide_summary(bids):
    return {b.bidder: (core.bid_total(b), b.stated_total.value if b.stated_total else None,
                       [ln.line_no for ln in b.lines]) for b in bids}


def test_wide_xlsx_tab_gives_one_record_per_bidder(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    for r in WIDE_ROWS:
        ws.append([c if c != "" else None for c in r])
    f = tmp_path / "tab.xlsx"
    wb.save(f)
    bids = core.parse_bid_file(f)
    assert _wide_summary(bids) == {"Orchid Works": (120.0, 120.0, ["1", "2"]), "Birch Supply": (132.0, 132.0, ["1", "2"]),
                                   "Cedar Co": (921.0, 926.0, ["1", "2"])}
    errs = {(e.bidder, e.kind) for e in core.check_bid_lines(bids)}
    assert {("Cedar Co", "outlier"), ("Cedar Co", "extension")} <= errs and ("Cedar Co", "sum") not in errs
    assert bids[0].lines[0].locator["sheet"] == "Sheet" and bids[0].lines[0].locator["row"] >= 1


def test_wide_pdf_tab_gives_one_record_per_bidder(tmp_path):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

    t = Table(WIDE_ROWS)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey)]))
    f = tmp_path / "tab.pdf"
    SimpleDocTemplate(str(f), pagesize=landscape(letter)).build([t])
    bids = core.parse_bid_file(f)
    assert {b.bidder for b in bids} == {"Orchid Works", "Birch Supply", "Cedar Co"}
    assert _wide_summary(bids)["Birch Supply"][:2] == (132.0, 132.0)


def test_wide_tab_with_names_in_the_price_headers(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Item", "Description", "Qty", "Orchid Unit Price", "Orchid Amount", "Birch Unit Price", "Birch Amount"])
    ws.append([1, "Panel", 2, 10.0, 20.0, 11.0, 22.0])
    f = tmp_path / "tab.xlsx"
    wb.save(f)
    assert {b.bidder: core.bid_total(b) for b in core.parse_bid_file(f)} == {"Orchid": 20.0, "Birch": 22.0}


def test_wide_tab_without_bidder_names_is_never_one_bidder(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Item", "Description", "Qty", "Unit Price", "Amount", "Unit Price", "Amount"])
    ws.append([1, "Panel", 2, 10.0, 20.0, 11.0, 22.0])
    f = tmp_path / "tab.xlsx"
    wb.save(f)
    (b,) = core.parse_bid_file(f)
    assert not b.lines and b.warnings[0].startswith("wide table")


def test_single_price_group_is_not_wide():
    grid = core.Grid([["Item", "Description", "Qty", "Unit Price", "Amount", "Total"], ["1", "Panel", "2", "10", "20", "20"]])
    lines, _, cols, _ = core.parse_grid(grid, "A")
    assert len(lines) == 1 and "_wide" not in cols


@needs_engine
def test_pipeline_wide_tab_is_split_by_bidder_and_unnamed_wide_tab_needs_review(state_dir, tmp_path):
    from openpyxl import Workbook

    from kaya.engine.runner import run_specialist

    wb = Workbook()
    ws = wb.active
    for r in WIDE_ROWS:
        ws.append([c if c != "" else None for c in r])
    good = tmp_path / "tab.xlsx"
    wb.save(good)
    env = run_specialist("bid_math_checker", {"bids": [{"path": str(good)}]}, base_dir=tmp_path).model_dump(mode="json")
    assert ("Cedar Co", "extension") in {(e["bidder"], e["kind"]) for e in env["result"]["errors"]}
    assert env["usage"]["llm_calls"] == 0
    assert all(e["verified"] for e in env["evidence"]), [e for e in env["evidence"] if not e["verified"]]
    wb2 = Workbook()
    ws2 = wb2.active
    ws2.append(["Item", "Description", "Qty", "Unit Price", "Amount", "Unit Price", "Amount"])
    ws2.append([1, "Panel", 2, 10.0, 20.0, 11.0, 22.0])
    bad = tmp_path / "unnamed.xlsx"
    wb2.save(bad)
    env = run_specialist("bid_math_checker", {"bids": [{"path": str(bad)}]}, base_dir=tmp_path).model_dump(mode="json")
    assert env["status"] == "needs_review" and env["usage"]["llm_calls"] == 0
