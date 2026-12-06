"""Offline tests for #28 invoice_three_way_match (FakeLLM, no network)."""
from __future__ import annotations

from evals.scorers.invoice_three_way_match import score
from kaya.engine.runner import run_specialist

SPEC = "invoice_three_way_match"
PO = {"po_number": "PO-7", "vendor": {"name": "Zed Works"}, "lines": [
    {"line": "1", "item_key": "a", "description": "centrifugal pump, 25 hp, model AB-100", "qty": 4, "unit_price": 100.0},
    {"line": "2", "item_key": "b", "description": "dry-type transformer, 500 kVA, model CD-200", "qty": 2,
     "unit_price": 500.0},
    {"line": "3", "item_key": "c", "description": "variable frequency drive, 60 hp, model EF-300", "qty": 1,
     "unit_price": 900.0}]}
INVOICE = """Invoice for PO-7
1 centrifugal pump 25 hp AB-100 qty 6 price 105.00 amount 630.00
2 dry-type transformer 500 kVA CD-200 qty 2 price 500.00 amount 1100.00
3 variable frequency drive 60 hp EF-300 qty 1 price 900.00 amount 900.00
4 steam boiler QQ-5 qty 1 price 50.00 amount 50.00
Subtotal 2680.00
Total 2700.00
"""


def _line(n, desc, model, qty, price, ext, seg):
    return {"line_label": str(n), "description": desc, "model": model, "qty": qty, "unit_price": price, "extended": ext,
            "seg_start": seg}


def _resp(po_ref="PO-7", total=2700.0, sub=2680.0):
    return {"parsed": {"is_invoice": True, "po_reference": po_ref, "lines": [
        _line(1, "centrifugal pump 25 hp", "AB-100", 6, 105.0, 630.0, 2),
        _line(2, "dry-type transformer 500 kVA", "CD-200", 2, 500.0, 1100.0, 3),
        _line(3, "variable frequency drive 60 hp", "EF-300", 1, 900.0, 900.0, 4),
        _line(4, "steam boiler", "QQ-5", 1, 50.0, 50.0, 5)],
        "subtotal": {"value": sub, "seg": 6}, "total": {"label": "Total", "value": total, "seg": 7}}}


def _run(tmp_path, fake_llm, resp, receipt=None, text=INVOICE):
    f = tmp_path / "inv.txt"
    f.write_text(text)
    fake_llm.add(resp, specialist=SPEC, result_model="InvoiceExtraction")
    rec = receipt if receipt is not None else [{"po_line": "1", "qty_received": 4}, {"po_line": "2", "qty_received": 2}]
    return run_specialist(SPEC, {"invoice_doc": {"path": str(f)}, "po": PO, "receipt": {"lines": rec}})


def test_all_discrepancy_kinds(tmp_path, state_dir, fake_llm):
    env = _run(tmp_path, fake_llm, _resp())
    assert env.status == "ok", (env.handoff, env.warnings)
    kinds = {(d["kind"], d["po_line"]) for d in env.result["discrepancies"]}
    assert kinds == {("qty_over_received", "1"), ("price_mismatch", "1"),
                     ("extension_error", "2"), ("unreceived_line", "3"), ("unknown_line", None),
                     ("total_error", None)}
    assert env.result["approve"] is False and all(e.verified for e in env.evidence)


def test_clean_invoice_is_approved(tmp_path, state_dir, fake_llm):
    text = "Invoice for PO-7\n1 centrifugal pump 25 hp AB-100 qty 4 price 100.00 amount 400.00\nTotal 400.00\n"
    resp = {"parsed": {"is_invoice": True, "po_reference": "PO-7", "lines": [
        _line(1, "centrifugal pump 25 hp", "AB-100", 4, 100.0, 400.0, 2)], "total": {"value": 400.0, "seg": 3}}}
    env = _run(tmp_path, fake_llm, resp, [{"po_line": "1", "qty_received": 4}], text)
    assert env.status == "ok" and env.result["approve"] is True and env.result["discrepancies"] == []


def test_wrong_po_reference_needs_review(tmp_path, state_dir, fake_llm):
    env = _run(tmp_path, fake_llm, _resp(po_ref="PO-8"))
    assert env.status == "needs_review" and env.result["approve"] is False


def test_unstated_amount_is_ignored(tmp_path, state_dir, fake_llm):
    env = _run(tmp_path, fake_llm, _resp(total=1234.0))
    assert not any(d["po_line"] is None and d["kind"] == "total_error" and d["found"] == "1234" for d in
                   env.result["discrepancies"])
    assert any("not in the cited text" in w for w in env.warnings)


def test_scorer():
    case = {"answer_key": {"expected_status": "ok", "discrepancy_kinds": ["price_mismatch"], "approve": False}}
    env = {"status": "ok", "result": {"discrepancies": [{"kind": "price_mismatch"}], "approve": False}}
    assert score(case, env)["primary"] == 1.0
    env["result"]["approve"] = True
    assert score(case, env)["primary"] == 0.5
