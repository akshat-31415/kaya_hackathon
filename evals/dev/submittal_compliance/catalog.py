"""Requirement catalogue for the #21 dev cases: real paragraphs of UFGS 26 33 53 (static UPS, a dev section).

Each entry names a paragraph of the section (ref as numbered by kaya.engine.ingest), the requirement fields a
specialist would extract from it (parameter, comparator, value, unit) and how a manufacturer data sheet might word it
(`label`, the sheet's unit, alternative units). The paragraph text itself is read from the section at build time.
Dev section only (data/splits.yaml).
"""
from __future__ import annotations

SECTION = "26 33 53"
SPEC_PATH = "data/processed/ufgs_sec/26 33 53.SEC"

# key, ref, parameter, comparator, value, unit, label (sheet wording), sheet unit, alt units [(unit, factor)]
NUMERIC = [
    ("vreg_bal", "2.4.7.c.1", "output voltage regulation, balanced load", "max", "1.0", "percent",
     "Output voltage tolerance, balanced load", "%", []),
    ("freg", "2.4.7.f", "output frequency regulation on internal oscillator", "max", "0.1", "percent",
     "Free-running frequency accuracy", "%", []),
    ("thd", "2.4.7.h", "output voltage THD, maximum total", "max", "4", "percent",
     "Output voltage distortion (THDu), linear load", "%", []),
    ("eff", "2.4.9.b", "system efficiency at full load", "min", "93", "percent",
     "Double-conversion efficiency at 100% load", "%", []),
    ("byp_ovl", "2.6.7.c", "static bypass continuous overload rating", "min", "110", "percent",
     "Bypass continuous overload capacity", "%", []),
    ("step", "2.4.8.1.a", "output voltage deviation on 100 percent load step", "max", "5", "percent",
     "Voltage deviation, 100% load step", "%", []),
    ("cover", "2.14.4", "maximum length of cell-terminal covers", "max", "1.83", "meters",
     "Terminal cover length (max)", "m", [("ft", 3.28084)]),
    ("life", "2.14.1.c", "battery rated service life", "min", "10", "years",
     "Battery design life", "years", [("months", 12.0)]),
    ("hist", "2.14.8.c", "battery monitor activity history", "min", "120", "days",
     "Battery monitor event log retention", "days", [("weeks", 1 / 7)]),
    ("meter", "2.8.1.2", "display meter accuracy", "max", "2", "percent",
     "Metering accuracy (true RMS)", "%", []),
    ("ripple", "2.5.1.2.7", "battery charger ripple voltage, RMS of float voltage", "max", "1", "percent",
     "Charger ripple voltage into battery", "%", []),
    ("byp_cont", "2.6.1", "static bypass switch continuous duty rating", "min", "100", "percent",
     "Static switch continuous rating, percent of UPS rating", "%", []),
    ("trans", "2.4.8.2.a", "output frequency transient deviation", "max", "0.6", "Hz",
     "Frequency excursion on transient", "Hz", []),
]
# key, ref, parameter, label, sentence meeting the requirement, sentence that does not
TEXT = [
    ("lift", "2.3.6.3", "lifting means for heavy drawout assemblies", "Drawout module handling",
     "A lifting device is supplied for the drawout power modules", "No lifting device is supplied; modules are moved by hand"),
    ("hotswap", "2.14.1.c", "hot-swappable fused battery modules", "Battery module serviceability",
     "Battery modules are hot-swappable and individually fused",
     "Battery modules require a UPS shutdown to replace"),
]
