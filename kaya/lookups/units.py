"""Units and conversions, implemented in code (no data file).

Canonical unit strings: kW, kVA, MVA, W, hp, V, kV, A, kA, Hz, %, dB(A), °C, °F, in, mm, ft, m, lb, kg, gal, L.
"""
from __future__ import annotations

import re

# canonical unit -> (dimension, factor to the dimension's base unit). Temperatures are handled separately.
_UNITS: dict[str, tuple[str, float]] = {
    "W": ("power", 1.0),
    "kW": ("power", 1e3),
    "MW": ("power", 1e6),
    "hp": ("power", 745.69987158227022),
    "VA": ("apparent_power", 1.0),
    "kVA": ("apparent_power", 1e3),
    "MVA": ("apparent_power", 1e6),
    "V": ("voltage", 1.0),
    "kV": ("voltage", 1e3),
    "A": ("current", 1.0),
    "kA": ("current", 1e3),
    "Hz": ("frequency", 1.0),
    "%": ("ratio", 1.0),
    "dB(A)": ("sound", 1.0),
    "°C": ("temperature", 1.0),
    "°F": ("temperature", 1.0),
    "mm": ("length", 0.001),
    "in": ("length", 0.0254),
    "ft": ("length", 0.3048),
    "m": ("length", 1.0),
    "kg": ("mass", 1.0),
    "lb": ("mass", 0.45359237),
    "L": ("volume", 0.001),
    "gal": ("volume", 0.003785411784),
}

# lower-cased alias -> canonical unit
_ALIASES: dict[str, str] = {
    "w": "W", "watt": "W", "watts": "W",
    "kw": "kW", "kilowatt": "kW", "kilowatts": "kW", "kwe": "kW", "kwm": "kW", "ekw": "kW",
    "mw": "MW", "megawatt": "MW", "megawatts": "MW",
    "hp": "hp", "horsepower": "hp", "bhp": "hp",
    "va": "VA", "kva": "kVA", "kilovolt-ampere": "kVA", "kilovolt-amperes": "kVA", "kilovolt amperes": "kVA",
    "mva": "MVA",
    "v": "V", "volt": "V", "volts": "V", "vac": "V", "vdc": "V", "v ac": "V", "volts ac": "V", "volts dc": "V",
    "kv": "kV", "kilovolt": "kV", "kilovolts": "kV",
    "a": "A", "amp": "A", "amps": "A", "ampere": "A", "amperes": "A",
    "ka": "kA", "kiloampere": "kA", "kiloamperes": "kA",
    "hz": "Hz", "hertz": "Hz",
    "%": "%", "percent": "%", "pct": "%",
    "db(a)": "dB(A)", "dba": "dB(A)", "db a": "dB(A)", "db (a)": "dB(A)",
    "°c": "°C", "c": "°C", "degc": "°C", "deg c": "°C", "degrees c": "°C", "degree c": "°C", "celsius": "°C",
    "degrees celsius": "°C", "ºc": "°C",
    "°f": "°F", "f": "°F", "degf": "°F", "deg f": "°F", "degrees f": "°F", "degree f": "°F", "fahrenheit": "°F",
    "degrees fahrenheit": "°F", "ºf": "°F",
    "mm": "mm", "millimeter": "mm", "millimeters": "mm", "millimetre": "mm", "millimetres": "mm",
    "in": "in", "in.": "in", "inch": "in", "inches": "in", '"': "in",
    "ft": "ft", "ft.": "ft", "foot": "ft", "feet": "ft", "'": "ft",
    "m": "m", "meter": "m", "meters": "m", "metre": "m", "metres": "m",
    "kg": "kg", "kilogram": "kg", "kilograms": "kg",
    "lb": "lb", "lbs": "lb", "lb.": "lb", "pound": "lb", "pounds": "lb",
    "l": "L", "liter": "L", "liters": "L", "litre": "L", "litres": "L",
    "gal": "gal", "gallon": "gal", "gallons": "gal",
}


def canonical_units() -> list[str]:
    """All canonical unit strings."""
    return list(_UNITS)


def normalize_unit(s: str | None) -> str | None:
    """Map a unit as written ("volts", "amperes", "degrees F", "dBA") to its canonical string, or None if unknown."""
    if s is None:
        return None
    t = s.strip()
    if t in _UNITS:
        return t
    low = re.sub(r"\s+", " ", t.lower()).strip()
    if low in _ALIASES:
        return _ALIASES[low]
    low2 = low.rstrip(".")
    return _ALIASES.get(low2)


def dimension(unit: str) -> str | None:
    """Physical dimension of a unit ("power", "voltage", ...), or None if unknown."""
    u = normalize_unit(unit)
    return _UNITS[u][0] if u else None


def same_dimension(a: str, b: str) -> bool:
    """True when both units are known and measure the same quantity."""
    da, db = dimension(a), dimension(b)
    return da is not None and da == db


def convert(value: float, from_unit: str, to_unit: str) -> float:
    """Convert value between compatible units. Raises ValueError for unknown or incompatible units."""
    f, t = normalize_unit(from_unit), normalize_unit(to_unit)
    if f is None or t is None:
        raise ValueError(f"unknown unit: {from_unit if f is None else to_unit!r}")
    if _UNITS[f][0] != _UNITS[t][0]:
        raise ValueError(f"incompatible units: {f} ({_UNITS[f][0]}) and {t} ({_UNITS[t][0]})")
    if _UNITS[f][0] == "temperature":
        celsius = value if f == "°C" else (value - 32.0) * 5.0 / 9.0
        return celsius if t == "°C" else celsius * 9.0 / 5.0 + 32.0
    return value * _UNITS[f][1] / _UNITS[t][1]


# Unit alternatives for the free-text parser, longest first so "kVA" wins over "V" and "degrees F" over "F".
_TEXT_UNITS = sorted(
    [a for a in _ALIASES if a not in ('"', "'", "c", "f", "a", "m", "l", "w", "v", "in", "in.", "ft.", "lb.")]
    + ["a", "m", "l", "w", "v", "in", "c", "f"],
    key=len, reverse=True,
)
_NUM = r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?"
_QTY_RE = re.compile(
    _NUM + r"(?:Y/\d+(?:\.\d+)?)?" + r"\s*(?:-\s*)?(" + "|".join(re.escape(u) for u in _TEXT_UNITS) + r")(?![A-Za-z0-9])",
    re.IGNORECASE,
)
# single letters that need a degree sign or a tight attachment to count as units
_AMBIGUOUS = {"c", "f", "m", "l", "a", "in", "w", "v"}


def parse_quantity(text: str) -> list[tuple[float, str, int, int]]:
    """Find numbers with units in free text: [(value, canonical_unit, start, end)].

    Handles thousands separators ("1,200 amperes"), decimals ("6.35 mm"), wye voltages ("480Y/277 volts" -> 480 V)
    and spelled-out temperatures ("100 degrees F"). Single-letter units such as "A" or "m" count only when written
    in their usual case right after the number.
    """
    out: list[tuple[float, str, int, int]] = []
    for m in _QTY_RE.finditer(text):
        raw_unit = m.group(3)
        low = raw_unit.lower()
        if low in _AMBIGUOUS:
            # require canonical case and no space for 1-letter units except V/A/W/m with a space (e.g. "480 V")
            if low in ("c", "f"):
                continue  # bare C/F are too ambiguous without a degree word or sign
            if low == "in":
                if raw_unit != "in":
                    continue
                # "in" is very often the preposition: only accept when attached or followed by a period
                tail = text[m.end():m.end() + 1]
                if " " in text[m.start(1):m.start(3)] and tail != ".":
                    continue
            elif raw_unit not in ("A", "V", "W", "m", "L"):
                continue
        unit = normalize_unit(raw_unit)
        if unit is None:
            continue
        number = m.group(1).replace(",", "") + ("." + m.group(2) if m.group(2) else "")
        out.append((float(number), unit, m.start(), m.end()))
    # temperatures with a degree sign: "40 °C", "104°F"
    for m in re.finditer(_NUM + r"\s*[°º]\s*([CF])(?![A-Za-z])", text):
        number = m.group(1).replace(",", "") + ("." + m.group(2) if m.group(2) else "")
        unit = "°C" if m.group(3) == "C" else "°F"
        if not any(s <= m.start() < e for _, _, s, e in out):
            out.append((float(number), unit, m.start(), m.end()))
    return sorted(out, key=lambda q: q[2])
