"""Offline tests for kaya.lookups (fixtures in tests/fixtures/lookups)."""
from __future__ import annotations

import csv
import time
from pathlib import Path

import pytest

from kaya.lookups import bls, leadtime, screening, units

FIX = Path(__file__).parent / "fixtures" / "lookups"
OFAC = str(FIX / "ofac_sdn_tiny.csv")
CSL = str(FIX / "csl_tiny.csv")


# ---------------------------------------------------------------- units

@pytest.mark.parametrize("raw,canon", [("volts", "V"), ("VAC", "V"), ("amperes", "A"), ("amps", "A"),
                                       ("kilowatts", "kW"), ("degrees F", "°F"), ("inches", "in"), ("pounds", "lb"),
                                       ("gallons", "gal"), ("liters", "L"), ("dBA", "dB(A)"), ("percent", "%"),
                                       ("kVA", "kVA"), ("MVA", "MVA"), ("Hz", "Hz"), ("nonsense", None)])
def test_normalize_unit(raw, canon):
    assert units.normalize_unit(raw) == canon


def test_convert():
    assert units.convert(1, "MVA", "kVA") == pytest.approx(1000)
    assert units.convert(0.25, "inch", "mm") == pytest.approx(6.35)
    assert units.convert(100, "°F", "°C") == pytest.approx(37.7778, rel=1e-4)
    assert units.convert(40, "°C", "°F") == pytest.approx(104)
    assert units.convert(1, "gal", "L") == pytest.approx(3.785411784)
    assert units.convert(2.2046226218, "lb", "kg") == pytest.approx(1.0)
    with pytest.raises(ValueError):
        units.convert(1, "kW", "kVA")
    with pytest.raises(ValueError):
        units.convert(1, "kW", "furlongs")
    assert units.same_dimension("kV", "volts") and not units.same_dimension("kW", "A")


def test_parse_quantity():
    q = units.parse_quantity("a bus of 1,200 amperes, barriers 6.35 mm thick, 480Y/277 volts AC, at 100 degrees F")
    vals = [(v, u) for v, u, _, _ in q]
    assert (1200.0, "A") in vals
    assert (6.35, "mm") in vals
    assert (480.0, "V") in vals
    assert (100.0, "°F") in vals
    text = "ambient 40 °C and 2000 kW, 2.5 MVA"
    q2 = units.parse_quantity(text)
    assert [(v, u) for v, u, _, _ in q2] == [(40.0, "°C"), (2000.0, "kW"), (2.5, "MVA")]
    for v, u, s, e in q2:
        assert text[s:e].startswith(str(int(v)) if v.is_integer() else str(v))


def test_parse_quantity_ignores_prepositions():
    assert units.parse_quantity("listed in 3 in the table") == []


# ---------------------------------------------------------------- screening

def test_normalize_name():
    assert screening.normalize_name("Acme Holdings, Ltd.") == "acme holdings"
    assert screening.normalize_name("The Acme Co.") == "acme"


def test_screen_fixture_exact_alias_and_variant():
    m = screening.screen("Zorvantic Holdings Limited", ofac_path=OFAC, csl_path=CSL)
    assert m and m[0].matched_name == "ZORVANTIC HOLDINGS LTD." and m[0].score == 100
    assert m[0].row == 1 and m[0].list_name == "OFAC SDN" and m[0].entry_id == "9001"
    alias = screening.screen("Zorva Trading", ofac_path=OFAC, csl_path=CSL)
    assert alias and alias[0].is_alias and alias[0].primary_name == "ZORVANTIC HOLDINGS LTD."
    typo = screening.screen("Velmora Precison Industries", ofac_path=OFAC, csl_path=CSL)
    assert typo and typo[0].row == 1 and typo[0].source_file == "csl_tiny.csv" and typo[0].score >= 85
    assert typo[0].country == "CN"


def test_screen_clean_name_and_subset_damping():
    assert screening.screen("Completely Different Name", ofac_path=OFAC, csl_path=CSL) == []
    # a single shared token must not produce a strong match against a long name
    assert screening.screen("Velmora", ofac_path=OFAC, csl_path=CSL, threshold=90) == []


def test_screen_country_flag():
    m = screening.screen("Kestrova Electric", country="DE", ofac_path=OFAC, csl_path=CSL)
    assert m and m[0].country_match is True


def test_screen_missing_file_is_clear(tmp_path):
    with pytest.raises(FileNotFoundError, match="not found"):
        screening.load_ofac(str(tmp_path / "nope.csv"))


def test_real_lists_if_present():
    ofac_path, csl_path = screening.default_paths()
    if not ofac_path.exists():
        pytest.skip("real OFAC list not present")
    with open(ofac_path, encoding="utf-8", errors="replace", newline="") as fh:
        first_name = next(csv.reader(fh))[1].strip()
    screening.screen("warm up the index")
    t0 = time.time()
    m = screening.screen(first_name)
    assert time.time() - t0 < 1.5
    assert m and m[0].score == 100 and m[0].matched_name == first_name


# ---------------------------------------------------------------- bls

def test_bls():
    p = FIX / "bls_tiny.json"
    pts = bls.get_series("TEST001", p)
    assert [x.period for x in pts] == ["2024-01", "2024-02"]
    assert bls.value_at("TEST001", "2024-02", p) == 110.5
    assert bls.value_at("TEST001", "2023-12", p) is None
    assert bls.get_series("NOPE", p) == []
    assert ("TEST001", "Test index A") in bls.available_series(p)
    assert bls.source_info(p)["source_url"].startswith("https://")


def test_bls_missing(tmp_path):
    with pytest.raises(FileNotFoundError, match="WP-DATA"):
        bls.load_series(tmp_path / "missing.json")


# ---------------------------------------------------------------- lead time

def test_leadtime(monkeypatch):
    monkeypatch.delenv("KAYA_LEADTIME_EXCLUDE_URLS", raising=False)
    p = FIX / "lead_time_tiny.csv"
    rows = leadtime.rows_for("Widget_Transformer", p)
    assert [r.row for r in rows] == [1, 2]
    assert rows[0].low_weeks is None and rows[0].mid_weeks == 40
    assert leadtime.categories(p) == ["gizmo_switch", "widget_transformer"]


def test_leadtime_exclude_urls(monkeypatch):
    p = FIX / "lead_time_tiny.csv"
    monkeypatch.setenv("KAYA_LEADTIME_EXCLUDE_URLS", " https://example.invalid/b , https://example.invalid/c/")
    rows = leadtime.load_rows(p)
    assert [r.row for r in rows] == [1]
    monkeypatch.delenv("KAYA_LEADTIME_EXCLUDE_URLS")
    assert len(leadtime.load_rows(p)) == 3


def test_leadtime_missing(tmp_path):
    with pytest.raises(FileNotFoundError, match="WP-DATA"):
        leadtime.load_rows(tmp_path / "missing.csv")
