"""Offline tests for #21 submittal_compliance: the deterministic comparison core and the scorer."""
from __future__ import annotations

import pytest

from kaya.specialists.submittal_compliance.compare import (
    compare, convert_to, parse_number, split_value_unit,
)


def test_parse_number_forms():
    assert parse_number("1,000 kW") == 1000.0
    assert parse_number("+/-1.0%") == 1.0
    assert parse_number("±0.5") == 0.5
    assert parse_number("-18 °C") == -18.0
    assert parse_number("none") is None
    assert parse_number(60) == 60.0


def test_split_value_unit():
    assert split_value_unit("1000 kWe") == (1000.0, "kWe")
    assert split_value_unit("75 mm (3 in)") == (75.0, "mm")
    assert split_value_unit("480") == (480.0, None)
    assert split_value_unit("n/a") == (None, None)


def test_convert_units():
    assert convert_to(2, "years", "months")[0] == pytest.approx(24)
    assert convert_to(0.25, "in", "mm")[0] == pytest.approx(6.35)
    assert convert_to(1, "kW", "W")[0] == pytest.approx(1000)
    assert convert_to(5, "working days", "calendar days")[0] is None
    assert convert_to(5, "volts", "mm")[0] is None
    assert convert_to(7, None, "mm")[0] == 7
    assert convert_to(10, "data points", "data point")[0] == 10


@pytest.mark.parametrize("cmp_,spec,unit,sub,subu,expected", [
    ("min", "1000", "kW", "1,200", "kW", "complies"),
    ("min", "1000", "kW", "900", "kW", "deviates"),
    ("min", "1000", "kW", "1", "MW", "complies"),
    ("min", "1000", "kW", "1250 kVA", None, "indeterminate"),
    ("max", "5", "percent", "±3.0%", None, "complies"),
    ("max", "5", "%", "6", "%", "deviates"),
    ("max", "50", "dB(A)", "50", "dBA", "complies"),
    ("eq", "60", "Hz", "60", "Hz", "complies"),
    ("eq", "60", "Hz", "50", "Hz", "deviates"),
    ("eq", "75", "mm", "3 in", None, "complies"),
    ("eq", "480", "volts", "480 V", None, "complies"),
    ("eq", "480", "volts", "208 V", None, "deviates"),
    ("min", "5", "years", "36", "months", "deviates"),
    ("min", "2", "years", "36", "months", "complies"),
    ("min", "24", "hours", "1", "day", "complies"),
    ("min", "5", "working days", "5", "calendar days", "indeterminate"),
])
def test_compare(cmp_, spec, unit, sub, subu, expected):
    assert compare(cmp_, spec, unit, sub, subu).status == expected


def test_compare_range_and_span():
    assert compare("range", "380", "V", "400", "V", spec_value_max="480").status == "complies"
    assert compare("range", "380", "V", "500", "V", spec_value_max="480").status == "deviates"
    assert compare("range", "380", "V", "380", "V").status == "indeterminate"  # no upper bound
    # a submitted span: min uses its low end, max its high end
    assert compare("min", "400", "V", "380", "V", submitted_value_max="480").status == "deviates"
    assert compare("max", "480", "V", "380", "V", submitted_value_max="415").status == "complies"
    assert compare("max", "400", "V", "380", "V", submitted_value_max="415").status == "deviates"


def test_compare_text_and_missing():
    assert compare("text", None, None, "yes").status == "indeterminate"
    assert compare("min", "5", "years", "not stated").status == "indeterminate"
    assert compare("min", None, None, "5").status == "indeterminate"
