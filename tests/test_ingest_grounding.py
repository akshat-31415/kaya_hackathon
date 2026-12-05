"""Ingestion, grounding and confidence."""
from __future__ import annotations

from conftest import MINI_SPEC

from kaya.engine import confidence, config, grounding, ingest
from kaya.schemas import Evidence, Finding, Locator


def test_sec_parse_numbers_paragraphs_and_skips_notes(state_dir):
    doc = ingest.ingest(MINI_SPEC)
    assert doc.kind == "sec" and doc.meta["section_number"] == "26 90 00"
    refs = [u.label for u in doc.units]
    assert refs == ["1.1", "1.2", "2.1", "2.1.a", "2.1.b", "2.1.b.1", "2.1.c", "2.1.1", "3.1"]
    assert "99 years" not in doc.full_text()  # editor notes are skipped
    assert doc.source_id.startswith("doc_") and len(doc.source_id) == 16


def test_spec_pdf_paragraphs_match_sec_refs(state_dir):
    pdf = config.repo_root() / "data/raw/specs/UFGS_26_23_00.pdf"
    doc = ingest.ingest(pdf)
    paras = ingest.spec_paragraphs(doc)
    refs = {p["ref"] for p in paras}
    assert doc.meta["section_number"] == "26 23 00"
    assert {"1.5.2", "2.2.1.a", "2.2.2.e", "3.4.1.a"} <= refs
    assert len(paras) > 200
    p = next(p for p in paras if p["ref"] == "2.2.2.e")
    assert "6.35 mm" in p["text"] and p["locator"]["page"] >= 1


def test_csv_rows_and_text_chunks(tmp_path, state_dir):
    f = tmp_path / "t.csv"
    f.write_text("name,qty\nalpha,3\nbeta,5\n")
    doc = ingest.ingest(f)
    assert [u.locator for u in doc.units] == [{"row": 1}, {"row": 2}]
    assert doc.units[1].text == "name: beta | qty: 5"
    t = tmp_path / "t.txt"
    t.write_text("line\n" * 2000)
    td = ingest.ingest(t)
    assert len(td.units) > 1 and td.units[0].locator["char_start"] == 0


def test_select_units_respects_budget(state_dir):
    doc = ingest.ingest(MINI_SPEC)
    sel = ingest.select_units(doc, "current rating amperes", budget_tokens=30)
    assert sel and any("800 amperes" in u.text for u in sel)
    assert len(sel) < len(doc.units)
    assert "<para ref=" in ingest.render_for_llm(doc, sel)


def _ev(eid, sid, quote, **loc):
    return Evidence(id=eid, source_id=sid, source_title="t", locator=Locator(**loc), quote=quote, verified=True)


def test_grounding_verifies_and_corrects(state_dir):
    doc = ingest.ingest(MINI_SPEC)
    docs = {doc.source_id: doc}
    evs = [
        _ev("E1", doc.source_id, "Continuous current rating of not less than 800 amperes", section="2.1.1"),
        _ev("E2", doc.source_id, "continuous  current rating of NOT less than 800 amperes", section="3.1"),  # wrong loc
        _ev("E3", doc.source_id, "Continuous current rating of not less than 900 amperes", section="2.1.1"),  # number
        _ev("E4", "doc_unknown", "x", section="1.1"),
    ]
    out, _, warns = grounding.ground(evs, [], docs)
    assert [e.verified for e in out] == [True, True, False, False]
    assert out[1].locator.section == "2.1.1"
    assert any("corrected" in w for w in warns)


def test_grounding_entities_and_caps(state_dir):
    doc = ingest.ingest(MINI_SPEC)
    docs = {doc.source_id: doc}
    evs = [_ev("E1", doc.source_id, "Rated voltage: 480 volts AC", section="2.1.a"),
           _ev("E2", doc.source_id, "not in the document", section="2.1.a")]
    fs = [Finding(id="F1", claim="480 V", confidence=0.9, evidence_ids=["E1"]),
          Finding(id="F2", claim="by Zorblax", confidence=0.9, evidence_ids=["E1"], entities=["Zorblax Industries"]),
          Finding(id="F3", claim="unsupported", confidence=0.9, evidence_ids=["E2"])]
    out_e, out_f, warns = grounding.ground(evs, fs, docs, input_text="{}")
    assert [f.id for f in out_f] == ["F1", "F3"]
    assert out_f[1].confidence <= 0.3
    out_f = confidence.apply_finding_confidence(out_f, out_e)
    assert out_f[0].confidence == 0.9 and out_f[1].confidence <= 0.2
    assert confidence.decide_status(0.8, 0.7, False) == "ok"
    assert confidence.decide_status(0.8, 0.7, True) == "needs_review"
