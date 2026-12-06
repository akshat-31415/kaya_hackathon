"""Offline tests for #8: deterministic core and scorer (no network, no LLM)."""
from __future__ import annotations

from dataclasses import dataclass

from evals.scorers import sanctions_debarment_screen as scorer
from kaya.specialists.sanctions_debarment_screen import core


@dataclass
class M:
    query: str
    list_name: str
    score: float
    entry_id: str = "1"
    primary_name: str = "ACME TRADING"
    source_file: str = "ofac_sdn.csv"
    row: int = 1


def test_band_edges():
    assert core.band(94.9) == "borderline" and core.band(95) == "strong" and core.band(85) == "borderline"
    assert core.band(84.9) == "none"


def test_dedupe_prefers_ofac_copy_of_sdn_entry():
    a = M("q", "OFAC SDN", 100)
    b = M("q", "Specially Designated Nationals (SDN) - Treasury Department", 100, source_file="csl.csv", row=9)
    c = M("q", "Entity List (EL) - Bureau of Industry and Security", 100, entry_id="", source_file="csl.csv", row=3)
    out = core.dedupe([b, a, c])
    assert len(out) == 2 and a in out and c in out


def test_verdicts_drop_only_borderline_different():
    ms = [M("q", "OFAC SDN", 90), M("q2", "OFAC SDN", 90, entry_id="2"), M("q3", "OFAC SDN", 97, entry_id="3")]
    kept = core.apply_verdicts(ms, {0: "different", 1: "unclear", 2: "different"})
    assert kept == ms[1:]
    assert core.borderline(ms) == ms[:2]


def test_programs_and_clear():
    assert core.split_programs("SDGT] [IRGC") == ["SDGT", "IRGC"]
    assert core.split_programs("CUBA; IRAN") == ["CUBA", "IRAN"]
    assert core.clear_names(["a", "b", "a"], [M("a", "x", 90)]) == ["b"]


CASE = {"trap": False, "answer_key": {"expected_status": ["ok"], "clear": ["z"],
                                      "matches": [{"query": "Acme Tradng Co", "matched_name": "ACME TRADING CO LTD"}]}}


def test_scorer_f1():
    env = {"status": "ok", "result": {"matches": [
        {"query": "Acme Tradng Co", "matched_name": "ACME TRADING CO LTD"},
        {"query": "Acme Tradng Co", "matched_name": "ACME TRADING CO LTD"},   # same entity in the second file
        {"query": "z", "matched_name": "ZED"}]}}
    out = scorer.score(CASE, env)
    assert out["metrics"]["tp"] == 1 and out["metrics"]["fp"] == 1 and out["metrics"]["fn"] == 0
    assert out["primary"] == round(2 * 0.5 * 1 / 1.5, 4)


def test_scorer_status_and_clean():
    assert scorer.score(CASE, {"status": "needs_review", "result": {"matches": []}})["primary"] == 0.0
    clean = {"trap": True, "answer_key": {"expected_status": ["not_found"], "matches": [], "clear": ["z"]}}
    assert scorer.score(clean, {"status": "not_found", "result": {"matches": []}})["primary"] == 1.0
    assert scorer.score(clean, {"status": "not_found", "result": {"matches": [
        {"query": "z", "matched_name": "q"}]}})["primary"] == 0.0
