"""Tests for evals/leakage_check.py, on a temporary fake held-out dir (never the real one)."""
from __future__ import annotations

import json

import pytest

from evals import leakage_check as lc

COINED = "Zorvanthic Quillworks"


@pytest.fixture()
def heldout(tmp_path):
    case_dir = tmp_path / "heldout" / "some_specialist" / "c1"
    case_dir.mkdir(parents=True)
    case = {"case_id": "c1", "specialist": "some_specialist", "split": "heldout", "kind": "synthetic",
            "input": {"vendor": {"name": COINED}, "year": 2024},
            "answer_key": {"model": "QX-9917", "total": 123456},
            "provenance": {"sources": ["data/raw/some/long/path/that/is/over/thirty/chars.pdf"]}}
    (case_dir / "case.json").write_text(json.dumps(case))
    return tmp_path / "heldout"


def test_hit_reported_as_hash(heldout, tmp_path, capsys):
    root = tmp_path / "leaky"
    root.mkdir()
    (root / "prompt.md").write_text("line one\nPrefer zorvanthic quillworks when unsure.\n")
    hits = lc.check(heldout, [root])
    assert len(hits) == 1
    assert hits[0].line == 2 and hits[0].kind == "name"
    assert COINED.lower() not in str(hits[0])
    assert lc.main(["--heldout", str(heldout), "--search", str(root)]) == 1
    assert "quillworks" not in capsys.readouterr().out.lower()


def test_clean_root_and_noise_exclusions(heldout, tmp_path):
    root = tmp_path / "clean"
    root.mkdir()
    # years and provenance paths are not distinctive; 1234567 does not contain 123456 as a whole token
    (root / "code.py").write_text("YEAR = 2024\nSRC = 'data/raw/some/long/path/that/is/over/thirty/chars.pdf'\n"
                                  "X = 1234567\n")
    assert lc.check(heldout, [root]) == []
    assert lc.main(["--heldout", str(heldout), "--search", str(root)]) == 0


def test_numbers_and_model_tokens(heldout, tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    (root / "a.yaml").write_text("price: 123456\nmodel: qx-9917\n")
    kinds = {h.kind for h in lc.check(heldout, [root])}
    assert "number" in kinds and kinds & {"model", "name"}


def test_empty_heldout(tmp_path, capsys):
    assert lc.main(["--heldout", str(tmp_path / "missing"), "--search", str(tmp_path)]) == 0
    assert "0 held-out cases" in capsys.readouterr().out


def test_dict_keys_and_round_totals_are_collected(tmp_path):
    import json as _json

    from evals.leakage_check import check, collect

    ho = tmp_path / "ho" / "x" / "c1"
    ho.mkdir(parents=True)
    (ho / "case.json").write_text(_json.dumps({"input": {}, "answer_key": {
        "base_totals": {"Quellmark Builders": 1250000}, "award": "Quellmark Builders", "items": [{"value": 650}]}}))
    _, needles = collect(tmp_path / "ho")
    assert "quellmark builders" in needles and "1250000" in needles and "650" not in needles
    assert "base_totals" not in needles
    root = tmp_path / "src"
    root.mkdir()
    (root / "a.md").write_text("winner Quellmark Builders\n")
    (root / "b.yaml").write_text("max_tokens: 16000\n")
    assert len(check(tmp_path / "ho", [root])) == 1


def test_numbers_normalised_both_ways_and_specialist_code_checked(tmp_path):
    import json as _json

    from evals.leakage_check import check

    ho = tmp_path / "ho" / "x" / "c1"
    ho.mkdir(parents=True)
    (ho / "case.json").write_text(_json.dumps({"input": {"note": "total $125,000"},
                                               "answer_key": {"base_totals": {"Bidr": 98000}}}))
    src = tmp_path / "kaya" / "specialists" / "x"
    src.mkdir(parents=True)
    (src / "hooks.py").write_text("TOTAL = 125000\nPLUG = 98000\n")
    (src / "prompt.md").write_text("A bid of 98,000 USD\n")
    (src / "spec.yaml").write_text("timeout_s: 98000\nbudget: 98000\n")
    eng = tmp_path / "kaya" / "engine"
    eng.mkdir(parents=True)
    (eng / "x.py").write_text("LIMIT = 98000\nBUDGET = 16000\n")
    hits = {(h.file.split("/")[-1], h.line) for h in check(tmp_path / "ho", [tmp_path / "kaya"])}
    assert ("hooks.py", 1) in hits and ("hooks.py", 2) in hits  # 125000 vs "$125,000"; total < 100,000 in .py
    assert ("prompt.md", 1) in hits  # 98000 vs "98,000"
    assert ("spec.yaml", 1) not in hits and ("spec.yaml", 2) in hits  # only known setting keys are exempt
    assert ("x.py", 1) in hits  # engine code: only allowlisted constants are exempt
