"""Offline tests for #27 delivery_document_matcher (FakeLLM, no network)."""
from __future__ import annotations

from evals.scorers.delivery_document_matcher import score
from kaya.engine.runner import run_specialist

SPEC = "delivery_document_matcher"
POS = [{"po_number": "PO-1", "vendor": {"name": "Zed Works"}, "lines": [
    {"line": "1", "item_key": "a", "description": "centrifugal pump, 25 hp, model AB-100", "qty": 4, "unit_price": 1},
    {"line": "2", "item_key": "b", "description": "dry-type transformer, 500 kVA, model CD-200", "qty": 2,
     "unit_price": 1}]}]
TICKET = """Delivery ticket
1 centrifugal pump, 25 hp AB-100 qty 4
2 dry-type transformer, 500 kVA CD-200 qty 3
3 centrifugal pump, 25 hp AB-101 qty 4
4 dry-type transformer, 750 kVA CD-200 qty 2
5 cooling tower cell ZZ-9 qty 1
"""


def _ex(*rows):
    return {"parsed": {"is_delivery_document": True, "lines": [
        {"line_label": str(i), "description": d, "model": m, "qty": q, "seg_start": i + 1}
        for i, (d, m, q) in enumerate(rows, 1)]}}


def _run(tmp_path, fake_llm, resp, text=TICKET):
    f = tmp_path / "ticket.txt"
    f.write_text(text)
    fake_llm.add(resp, specialist=SPEC, result_model="DeliveryExtraction")
    return run_specialist(SPEC, {"delivery_doc": {"path": str(f)}, "pos": POS})


def test_every_status(tmp_path, state_dir, fake_llm):
    env = _run(tmp_path, fake_llm, _ex(("centrifugal pump, 25 hp", "AB-100", 4), ("dry-type transformer, 500 kVA", "CD-200", 3),
                                       ("centrifugal pump, 25 hp", "AB-101", 4), ("dry-type transformer, 750 kVA", "CD-200", 2),
                                       ("cooling tower cell", "ZZ-9", 1)))
    assert env.status == "ok", (env.handoff, env.warnings)
    got = [(l["doc_line"], l["status"], l["po_number"], l["po_line"]) for l in env.result["lines"]]
    assert got == [("1", "match", "PO-1", "1"), ("2", "qty_mismatch", "PO-1", "2"),
                   ("3", "model_mismatch", "PO-1", "1"), ("4", "rating_mismatch", "PO-1", "2"),
                   ("5", "unknown_item", None, None)]
    assert all(e.verified for e in env.evidence)


def test_invented_line_and_unverified_quantity_are_dropped(tmp_path, state_dir, fake_llm):
    env = _run(tmp_path, fake_llm, _ex(("centrifugal pump, 25 hp", "AB-100", 9), ("steam boiler", "QQ-77", 1)))
    assert env.status == "needs_review"
    assert any("quantity" in w for w in env.warnings) and any("not supported" in w for w in env.warnings)


def test_unreadable_document_needs_review(tmp_path, state_dir, fake_llm):
    f = tmp_path / "empty.txt"
    f.write_text("   \n")
    env = run_specialist(SPEC, {"delivery_doc": {"path": str(f)}, "pos": POS})
    assert env.status == "needs_review"


def test_scorer():
    case = {"answer_key": {"expected_status": "ok", "lines": [
        {"doc_line": "1", "po_number": "PO-1", "po_line": "1", "status": "match"},
        {"doc_line": "2", "po_number": None, "po_line": None, "status": "unknown_item"}]}}
    env = {"status": "ok", "result": {"lines": [{"doc_line": "1", "po_number": "PO-1", "po_line": "1", "status": "match"},
                                               {"doc_line": "2", "status": "unknown_item"},
                                               {"doc_line": "3", "status": "match"}]}}
    assert abs(score(case, env)["primary"] - 2 / 3) < 1e-3
