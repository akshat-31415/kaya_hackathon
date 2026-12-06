"""Hand-checked requirement banks for held-out UFGS sections. Each row: (ref, parameter, value, unit, comparator, mandatory,
category). The builder verifies that `value` appears in the parsed paragraph text for `ref`."""
import json
import re
from common import DATA, norm

R = lambda *a: a  # noqa: E731

BANKS = {
    "26 36 23": [
        R("1.4.1", "listing standard", "UL 1008", None, "text", True, "standard"),
        R("1.4.2", "nameplate character height", "3 mm", "mm", "min", True, "marking"),
        R("1.4.4", "years in commercial use before bid opening", "2 years", "years", "min", True, "qualification"),
        R("1.4.4.2", "maximum age of equipment at delivery", "1 years", "years", "max", True, "qualification"),
        R("1.6", "operating altitude", "1,000 meters", "m", "max", True, "environment"),
        R("1.6", "operating relative humidity", "0 to 90 percent", "percent", "range", True, "environment"),
        R("2.1.1", "undervoltage dropout adjustment range", "75-98 percent", "percent", "range", True, "performance"),
        R("2.1.1", "undervoltage pickup adjustment range", "85-100 percent", "percent", "range", True, "performance"),
        R("2.1.2", "commit-to-start delay adjustment range", "0.0-6.0 seconds", "seconds", "range", True, "performance"),
        R("2.1.3", "frequency pickup adjustment range", "90-97 percent", "percent", "range", True, "performance"),
        R("2.1.4", "transfer to alternate source time delay range", "0-5 minutes", "minutes", "range", True, "performance"),
        R("2.1.5", "re-transfer to normal source time delay range", "0-30 minutes", "minutes", "range", True, "performance"),
        R("2.1.6", "exerciser running period range", "10-30 minutes", "minutes", "range", True, "performance"),
        R("2.1.6", "exerciser factory exercise cycle", "7-day exercise cycle", "days", "eq", True, "performance"),
        R("2.5", "remote annunciator minimum screen size", "175 mm", "mm", "min", True, "performance"),
        R("2.6.1", "prototype factory test standard", "UL 1008", None, "text", True, "testing"),
        R("3.3", "notice to Contracting Officer before tests", "15 days", "days", "min", True, "testing"),
        R("3.3.3", "infrared scan deadline after Final Acceptance", "60 days", "days", "max", True, "testing"),
        R("3.3.3", "follow-up infrared scan timing", "11 months", "months", "eq", True, "testing"),
        R("3.4", "operator training duration", "4 hours", "hours", "min", True, "training"),
    ],
    "26 24 13": [
        R("1.5.4", "years in commercial use before bid opening", "2 years", "years", "min", True, "qualification"),
        R("1.5.4.1", "field operation record for alternative qualification", "6000 hours", "hours", "min", True, "qualification"),
        R("1.6.3", "spare fuses of each type and size", "Quantity 2", None, "min", True, "spares"),
        R("2.2", "switchboard standards", "NEMA PB 2 and UL 891", None, "text", True, "standard"),
        R("2.2.8", "heater supply voltage", "120-volt", "V", "eq", True, "equipment"),
        R("2.2.8", "heater minimum capacity", "250 watts minimum", "W", "min", True, "equipment"),
        R("2.2.8", "section temperature control range", "15 to 32 degrees C", "degC", "range", True, "equipment"),
        R("2.4", "nameplate thickness", "3 mm", "mm", "eq", True, "marking"),
        R("2.5.1", "notice before manufacturer test", "30 calendar days", "days", "min", True, "testing"),
        R("2.5.1", "notice of changes to test date", "15 calendar days", "days", "min", True, "testing"),
        R("3.2.2", "ground cable minimum size", "No. 4/0 AWG", "AWG", "min", True, "installation"),
        R("3.2.2", "ground cable depth below grade", "610 mm", "mm", "min", True, "installation"),
        R("3.4.1", "exterior slab minimum thickness", "200 mm", "mm", "min", True, "installation"),
        R("3.4.1", "gravel base thickness", "150 mm", "mm", "eq", True, "installation"),
        R("3.4.1", "slab top height above finished grade", "100 mm", "mm", "eq", True, "installation"),
        R("3.4.1", "slab edge chamfer", "15 mm", "mm", "eq", True, "installation"),
        R("3.4.2", "interior slab minimum thickness", "100 mm", "mm", "min", True, "installation"),
        R("3.4.2", "interior slab projection beyond equipment", "200 mm", "mm", "min", True, "installation"),
        R("3.5", "breaker settings request lead time", "30 days", "days", "min", True, "submittal"),
        R("3.5.1.6", "ground test wait after rainfall", "48 hours", "hours", "min", True, "testing"),
        R("2.2.6.1", "meter accuracy", "plus/minus one percent", "percent", "eq", True, "equipment"),
    ],
    "26 32 15": [
        R("1.4.3", "maximum vibration displacement", "0.15 mm", "mm", "max", True, "performance"),
        R("1.4.3", "vibration velocity limit", "24 mm/second", "mm/s", "max", True, "performance"),
        R("1.4.4", "torsional analysis speed margin", "10 percent", "percent", "eq", True, "analysis"),
        R("1.4.7", "manufacturer minimum experience", "3 years", "years", "min", True, "qualification"),
        R("2.1.2.1", "emission standard", "40 CFR 60 Subpart IIII", None, "text", True, "environmental"),
        R("2.1.3", "power rating standard", "EGSA 101P", None, "text", True, "standard"),
        R("2.2.1", "nameplate material thickness", "16 gage", "gage", "min", True, "marking"),
        R("2.4.5", "pipe schedule for pipe smaller than 50 mm", "Schedule 80", None, "text", True, "materials"),
        R("2.4.8", "motor maximum speed", "1800 rpm", "rpm", "max", True, "equipment"),
        R("2.6.4.4", "low fuel level alarm point", "70 percent", "percent", "eq", True, "fuel system"),
        R("2.6.4.4", "overfill alarm point", "95 percent", "percent", "eq", True, "fuel system"),
        R("2.6.5.3", "day tank drain bucket clearance height", "305 mm", "mm", "min", True, "fuel system"),
        R("2.14.4", "alarm annunciator battery duration", "90 minutes", "minutes", "min", True, "starting system"),
        R("2.14.4", "alarm annunciator minimum battery voltage", "87.5 percent", "percent", "min", True, "starting system"),
        R("2.14.6.1", "glow plug starting ambient temperature", "-32 degrees C", "degC", "min", True, "starting system"),
        R("2.14.6.2", "jacket coolant temperature control band", "1.7 degrees C", "degC", "max", True, "starting system"),
        R("2.14.3.2", "battery charger standard", "UL 1236", None, "text", True, "standard"),
        R("2.16.1", "maximum current difference between phases", "2 percent", "percent", "max", True, "performance"),
        R("2.16.2", "maximum voltage difference between phases", "1 percent", "percent", "max", True, "performance"),
        R("2.16.3", "maximum voltage deviation factor", "10 percent", "percent", "max", True, "performance"),
        R("2.16.3", "maximum total harmonic content", "5.0 percent", "percent", "max", True, "performance"),
        R("2.16.3", "maximum single harmonic content", "3.0 percent", "percent", "max", True, "performance"),
        R("2.17", "rectifier minimum safety factor", "300 percent", "percent", "min", True, "equipment"),
        R("2.17.1", "EMI suppression standard", "MIL-STD-461", None, "text", True, "standard"),
        R("2.22.2", "analog instrument scale", "250 degree scales", "degrees", "eq", True, "equipment"),
        R("2.22.2", "analog instrument minimum accuracy", "99 percent", "percent", "min", True, "equipment"),
        R("2.30.2", "notice before factory tests", "14 days", "days", "min", True, "testing"),
        R("2.26.1", "valve-regulated lead-acid batteries", "not acceptable", None, "text", True, "equipment"),
    ],
    "26 12 19": [
        R("1.5.3", "years in commercial use before bid opening", "2 years", "years", "min", True, "qualification"),
        R("1.5.3.1", "field operation record for alternative qualification", "6000 hours", "hours", "min", True, "qualification"),
        R("1.5.3.2", "maximum equipment age at delivery", "3 years", "years", "max", True, "qualification"),
        R("2.2", "pad-mounted transformer standards", "IEEE C57.12.34", None, "text", True, "standard"),
        R("2.2.2", "temperature rise", "65 degrees C", "degC", "max", True, "performance"),
        R("2.2.2", "reference ambient temperature", "30 degrees C", "degC", "eq", True, "performance"),
        R("2.2.2", "frequency", "60 hertz", "Hz", "eq", True, "performance"),
        R("2.2.2.1", "no-load loss reference temperature", "20 degrees C", "degC", "eq", True, "performance"),
        R("2.2.2.1", "load loss reference temperature", "55 degrees C", "degC", "eq", True, "performance"),
        R("2.2.2.1", "efficiency reference load", "50 percent", "percent", "eq", True, "performance"),
        R("2.2.3", "fluid fire point", "300 degrees C", "degC", "min", True, "equipment"),
        R("2.2.3", "fluid dielectric strength", "33 kV", "kV", "min", True, "equipment"),
        R("2.2.4", "stainless base zone above pad", "75 mm", "mm", "eq", True, "equipment"),
        R("2.5", "grounding standard", "UL 467", None, "text", True, "standard"),
        R("2.7", "concrete compressive strength", "30 MPa", "MPa", "min", True, "installation"),
        R("2.8.1", "notice before manufacturer test", "30 calendar days", "days", "min", True, "testing"),
        R("2.8.1", "notice of changes to test date", "15 calendar days", "days", "min", True, "testing"),
        R("3.2.2", "ground rod spacing", "3000 mm", "mm", "min", True, "installation"),
        R("3.5", "maximum warning sign spacing", "9 meters", "m", "max", True, "installation"),
        R("3.6", "slab minimum thickness", "200 mm", "mm", "min", True, "installation"),
        R("3.6", "gravel base thickness", "150 mm", "mm", "eq", True, "installation"),
        R("3.7.2", "notice before checking and testing", "5 working days", "days", "min", True, "testing"),
    ],
}


def parsed(section: str) -> dict:
    f = DATA / "processed" / "ufgs_parsed" / (section.replace(" ", "_") + ".json")
    return json.loads(f.read_text())


def para_text(section: str) -> dict[str, str]:
    return {p["ref"]: p["text"] for p in parsed(section)["paragraphs"]}


def verify_bank(section: str) -> list[str]:
    """Return a list of problems (values not found in their paragraph)."""
    pt = para_text(section)
    bad = []
    for row in BANKS[section]:
        ref, param, value = row[0], row[1], row[2]
        t = norm(pt.get(ref, ""))
        if not t:
            bad.append(f"{section} {ref}: no such paragraph")
        elif norm(value) not in t:
            bad.append(f"{section} {ref}: value {value!r} not in text")
    return bad


def sentence_for(section: str, ref: str, value: str) -> str:
    t = para_text(section)[ref]
    sents = re.split(r"(?<=[.;])\s+", t)
    for s in sents:
        if norm(value) in norm(s):
            return s[:400]
    return t[:400]


if __name__ == "__main__":
    for s in BANKS:
        print(s, len(BANKS[s]), verify_bank(s))
