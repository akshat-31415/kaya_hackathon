"""Offline tests for #23 quote_po_reconciler (FakeLLM, no network)."""
from __future__ import annotations

from evals.scorers.quote_po_reconciler import score
from kaya.datagen.xlsx import render_xlsx
from kaya.engine import ingest
from kaya.engine.runner import run_specialist
from kaya.specialists.quote_po_reconciler import core, extract

SPEC = "quote_po_reconciler"
HEAD = ["Line", "Description", "Model", "Qty", "Unit price", "Extended", "Delivery date"]


def _doc(path, lines, payment, incoterms):
    render_xlsx(path, {"Lines": [HEAD] + lines, "Terms": [["Term", "Value"], ["Payment terms", payment],
                                                         ["Incoterms", incoterms]]})
    return path


def _segs(path):
    return extract.segments(ingest.ingest({"path": str(path)}, "."))


def _ext(path, models, qtys, prices, exts, dates, payment_seg, inco_seg, vendor="Zed Works"):
    segs = _segs(path)
    first = next(s.n for s in segs if s.text.startswith("Line: 1"))
    return {"is_expected_type": True, "vendor": vendor,
            "lines": [{"line_label": str(i + 1), "description": ["pump, 25 hp", "valve, 4 in"][i], "model": models[i],
                       "qty": qtys[i], "unit_price": prices[i], "extended": exts[i], "delivery_date": dates[i],
                       "seg_start": first + i, "seg_end": first + i} for i in range(2)],
            "payment_terms": {"text": segs[payment_seg - 1].text.split("Value: ")[-1], "seg": payment_seg},
            "incoterms": {"text": segs[inco_seg - 1].text.split("Value: ")[-1], "seg": inco_seg}}


def _setup(tmp_path, fake_llm, po_line1, po_pay="Net 45", po_inco="FOB Origin", po_ext=None, vendor_po="Zed Works"):
    ql = [[1, "pump, 25 hp", "AB-100", 4, 100.0, 400.0, "2027-05-01"],
          [2, "valve, 4 in", "CD-200", 10, 20.0, 200.0, "2027-05-10"]]
    pl = [po_line1, [2, "valve, 4 in", "CD-200", 10, 20.0, 200.0, "2027-05-10"]]
    q = _doc(tmp_path / "quote.xlsx", ql, "Net 30 days", "FOB Origin")
    p = _doc(tmp_path / "po.xlsx", pl, po_pay, po_inco)
    sq, sp = _segs(q), _segs(p)
    pay_q = next(s.n for s in sq if "Payment terms" in s.text)
    pay_p = next(s.n for s in sp if "Payment terms" in s.text)
    qe = _ext(q, ["AB-100", "CD-200"], [4, 10], [100, 20], [400, 200], ["2027-05-01", "2027-05-10"], pay_q, pay_q + 1)
    pe = _ext(p, [po_line1[2], "CD-200"], [po_line1[3], 10], [po_line1[4], 20], [po_ext or po_line1[5], 200],
              [po_line1[6], "2027-05-10"], pay_p, pay_p + 1, vendor_po)
    fake_llm.add({"parsed": {"quote": qe, "po": pe}}, specialist=SPEC, result_model="PairExtraction")
    return {"quote_doc": {"path": str(q)}, "po_doc": {"path": str(p)}}


def test_seeded_mismatches_found(tmp_path, state_dir, fake_llm):
    inp = _setup(tmp_path, fake_llm, [1, "pump, 25 hp", "AB-100", 5, 100.0, 500.0, "2027-05-15"])
    env = run_specialist(SPEC, inp)
    assert env.status == "ok", (env.handoff, env.warnings)
    got = {(m["field"], tuple(m["line_keys"])): (m["quote_value"], m["po_value"]) for m in env.result["mismatches"]}
    assert got == {("qty", ("1",)): ("4", "5"), ("extended", ("1",)): ("400", "500"), ("delivery_date", ("1",)): ("2027-05-01", "2027-05-15"),
                   ("payment_terms", ()): ("Net 30 days", "Net 45")}
    assert all(e.verified for e in env.evidence) and len(env.evidence) >= 4


def test_extension_and_model_and_clean(tmp_path, state_dir, fake_llm):
    inp = _setup(tmp_path, fake_llm, [1, "pump, 25 hp", "AB-101", 4, 100.0, 450.0, "2027-05-01"], po_pay="Net 30")
    env = run_specialist(SPEC, inp)
    fields = sorted(m["field"] for m in env.result["mismatches"])
    assert fields == ["extended", "model"], (fields, env.warnings)


def test_no_mismatch_is_ok_with_empty_list(tmp_path, state_dir, fake_llm):
    inp = _setup(tmp_path, fake_llm, [1, "pump, 25 hp", "AB-100", 4, 100.0, 400.0, "2027-05-01"], po_pay="Net 30")
    env = run_specialist(SPEC, inp)
    assert env.status == "ok" and env.result["mismatches"] == [] and env.findings


def test_other_vendor_needs_review(tmp_path, state_dir, fake_llm):
    inp = _setup(tmp_path, fake_llm, [1, "pump, 25 hp", "AB-100", 4, 100.0, 400.0, "2027-05-01"],
                 vendor_po="Quartz Machines")
    assert run_specialist(SPEC, inp).status == "needs_review"


def test_unstated_number_is_ignored(tmp_path, state_dir, fake_llm):
    inp = _setup(tmp_path, fake_llm, [1, "pump, 25 hp", "AB-100", 4, 100.0, 400.0, "2027-05-01"], po_pay="Net 30")
    rule = fake_llm.rules[0]["response"]["parsed"]
    rule["po"]["lines"][0]["qty"] = 7  # the model reports a quantity the PO row does not contain
    env = run_specialist(SPEC, inp)
    assert not any(m["field"] == "qty" for m in env.result["mismatches"])
    assert any("not stated" in w for w in env.warnings)


def test_term_comparison():
    assert core.same_payment("Net 30 days", "net 30") and not core.same_payment("Net 30", "Net 45")
    assert core.same_incoterms("FOB Origin", "FOB origin point") and not core.same_incoterms("FOB Origin", "FOB Destination")
    assert not core.same_incoterms("EXW Factory", "DAP Site")


def test_scorer():
    case = {"answer_key": {"expected_status": "ok", "mismatches": [{"field": "qty", "line_keys": ["1"]},
                                                                  {"field": "payment_terms"}]}}
    env = {"status": "ok", "result": {"mismatches": [{"field": "qty", "line_keys": ["1"]},
                                                      {"field": "payment_terms", "line_keys": []}]}}
    assert score(case, env)["primary"] == 1.0
    env["result"]["mismatches"].append({"field": "model", "line_keys": ["2"]})
    assert 0 < score(case, env)["primary"] < 1
