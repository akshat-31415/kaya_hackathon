"""Shared synthetic purchase data for the WP-F dev cases (fictional vendors from the dev pool; fictional models)."""
from __future__ import annotations

import random
from datetime import date, timedelta

from kaya.datagen import names

CATALOG = [
    ("dry-type transformer, 500 kVA", 18500.0), ("centrifugal pump, 25 hp", 6400.0),
    ("variable frequency drive, 60 hp", 5200.0), ("diesel generator set, 750 kW", 142000.0),
    ("distribution switchboard, 2000 A", 38500.0), ("UPS module, 100 kVA", 21000.0),
    ("air handling unit, 12000 cfm", 27500.0), ("medium-voltage switchgear, 15 kV", 88000.0),
    ("fire pump, 1500 gpm", 54000.0), ("cooling tower cell, 500 ton", 61000.0),
    ("power distribution unit, 150 kVA", 9800.0), ("motor control center, 800 A", 45500.0),
]
PAYMENT = ["Net 30", "Net 45", "Net 60", "2/10 Net 30"]
INCOTERMS = ["FOB Origin", "FOB Destination", "DAP Site", "EXW Factory", "DDP Site"]


def model_no(rng: random.Random, used: set[str]) -> str:
    while True:
        m = f"{rng.choice('ABCDEFGHJKLMNPRSTUVWXYZ')}{rng.choice('ABCDEFGHJKLMNPRSTUVWXYZ')}-{rng.randint(1000, 9999)}"
        if m not in used:
            used.add(m)
            return m


def make_po(seed: int, n_lines: int, vendor_idx: int = 0) -> dict:
    """A purchase order: vendor, lines (description, model, qty, unit price, delivery date) and terms."""
    rng = random.Random(seed)
    vendor = names.pick("dev", vendor_idx + 1, seed)[vendor_idx]
    used: set[str] = set()
    lines = []
    for i, (desc, price) in enumerate(rng.sample(CATALOG, n_lines), 1):
        qty = rng.choice([1, 2, 3, 4, 6, 8, 12])
        up = round(price * rng.uniform(0.9, 1.1), 2)
        lines.append({"line": str(i), "description": desc, "model": model_no(rng, used), "qty": float(qty),
                      "unit_price": up, "extended": round(qty * up, 2),
                      "delivery": (date(2027, 4, 1) + timedelta(days=rng.randint(0, 120))).isoformat()})
    return {"vendor": vendor, "lines": lines, "payment": rng.choice(PAYMENT), "incoterms": rng.choice(INCOTERMS),
            "delivery": (date(2027, 4, 1) + timedelta(days=rng.randint(0, 120))).isoformat(),
            "number": f"{seed % 10000:04d}{rng.randint(10, 99)}"}


def money(v: float) -> str:
    return f"{v:,.2f}"


def nice_date(iso: str, style: int = 0) -> str:
    d = date.fromisoformat(iso)
    return [d.strftime("%B %-d, %Y"), d.isoformat(), d.strftime("%-d %b %Y")][style % 3]
