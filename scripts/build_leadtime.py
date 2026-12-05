"""Build data/processed/lead_time_reference.csv from the plan.md 11.3 sources only.

Every row carries a quote that must appear verbatim (whitespace-normalised) in a saved source under data/raw/leadtime/.
A row whose quote is not found is dropped and logged. Months and years are converted in Python (1 month = 4.345 weeks,
1 year = 52.14 weeks).
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
LT = ROOT / "data" / "raw" / "leadtime"
MONTH_W, YEAR_W = 4.345, 52.14

U_WM_PDF = "https://www.powermag.com/wp-content/uploads/2026/01/making-the-connection-executive-summary-september-2025.pdf"
U_POWER = "https://powermag.com/transformers-in-2026-shortage-scramble-or-self-inflicted-crisis/"
U_WM_WEB = "https://www.woodmac.com/link/0b3844ecff9f4be986bafa4a487c060a.aspx"
U_NIAC = ("https://cisa.gov/sites/default/files/2024-06/DRAFT_NIAC_Addressing%20the%20Critical%20Shortage%20of%20Power%20"
          "Transformers%20to%20Ensure%20Reliability%20of%20the%20U.S.%20Grid_Report_06052024_508c.pdf")
U_DCF = ("https://www.datacenterfrontier.com/energy/article/55281190/generac-sharpens-focus-on-data-center-power-with-"
         "scalable-diesel-and-natural-gas-generators")
U_CAP = "https://capacityglobal.com/news/two-year-generator-waits-push-data-centre-builders-tp-procure/"

F_WM_PDF = "woodmac_acp_making_the_connection_exec_summary_2025-09.pdf"
F_POWER = "powermag_transformers_in_2026_2026-01-02.txt"
F_WM_WEB = "woodmac_transformer_shortage_2024-04-02.txt"
F_NIAC = "niac_power_transformers_draft_2024-06.txt"
F_DCF = "datacenterfrontier_generac_2025-04-10.txt"
F_CAP = "capacity_two_year_generator_waits_2026-10-15.txt"

GEN_Q = "generators can take two years to arrive and high-voltage transformers 12 to 18 months, depending on capacity"
TREND_Q = "Transformer lead times have been increasing for the last 2 years - from around 50 weeks in 2021, to 120 weeks on average in 2024."
RANGE_Q = "have lead times ranging from 80 to 210 weeks"

# (category, low, mid, high, as_of, url, file, quote, kind)
ROWS = [
    ("power_transformer", None, 128.0, None, "2025-Q2", U_WM_PDF, F_WM_PDF,
     "Power transformer lead times eased in Q2 falling by 10 weeks to an average of 128 weeks.", "survey_average"),
    ("gsu_transformer", None, 143.0, None, "2025-Q2", U_WM_PDF, F_WM_PDF,
     "easing to 143 weeks on average", "survey_average"),
    ("gsu_transformer", None, 144.0, None, "2025-Q2", U_POWER, F_POWER,
     "GSUs 144 weeks in WoodMac’s second quarter 2025 survey", "survey_average"),
    ("switchgear", None, 44.0, None, "2025-Q2", U_WM_PDF, F_WM_PDF,
     "switchgear edged down to an average of 44 weeks", "survey_average"),
    ("switchgear", None, 44.0, None, "2025-Q2", U_POWER, F_POWER,
     "switchgear averaged 44 weeks in Q2 2025", "survey_average"),
    ("large_power_or_gsu_transformer", 80.0, None, 210.0, "2024-04-02", U_WM_WEB, F_WM_WEB, RANGE_Q, "range"),
    ("large_power_or_gsu_transformer", 80.0, None, 210.0, "2024-06", U_NIAC, F_NIAC, RANGE_Q, "range"),
    ("transformer_average_2021", None, 50.0, None, "2021", U_WM_WEB, F_WM_WEB, TREND_Q, "survey_average"),
    ("transformer_average_2024", None, 120.0, None, "2024", U_WM_WEB, F_WM_WEB, TREND_Q, "survey_average"),
    ("generator_diesel_datacenter_one_maker", 50.0, None, 60.0, "2025-04-10", U_DCF, F_DCF,
     "Generac is positioning its 50–60 week lead time", "vendor_claim"),
    ("power_systems_and_switchgear_industry_norm", 70.0, None, 90.0, "2025-04-10", U_DCF, F_DCF,
     "shorter than many industry norms that now stretch into 70–90 weeks due to supply chain constraints in power systems and switchgear",
     "range"),
    ("generator", None, round(2 * YEAR_W, 1), None, "2026-10-15", U_CAP, F_CAP, GEN_Q, "anecdote"),
    ("hv_transformer", round(12 * MONTH_W, 1), None, round(18 * MONTH_W, 1), "2026-10-15", U_CAP, F_CAP, GEN_Q, "anecdote"),
]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("­", "")).strip()


def source_text(name: str) -> str:
    p = LT / name
    if p.suffix == ".pdf":
        return norm("\n".join(pg.get_text("text") for pg in pymupdf.open(p)))
    return norm(p.read_text())


def main() -> None:
    cache: dict[str, str] = {}
    kept, dropped = [], []
    for cat, lo, mid, hi, asof, url, fname, quote, kind in ROWS:
        if fname not in cache:
            cache[fname] = source_text(fname) if (LT / fname).exists() else ""
        if norm(quote) in cache[fname]:
            kept.append([cat, lo if lo is not None else "", mid if mid is not None else "",
                         hi if hi is not None else "", asof, url, norm(quote), kind])
        else:
            dropped.append((cat, fname))
    out = ROOT / "data" / "processed" / "lead_time_reference.csv"
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["category", "low_weeks", "mid_weeks", "high_weeks", "as_of", "source_url", "quote", "kind"])
        w.writerows(kept)
    print(f"kept {len(kept)}, dropped {len(dropped)}: {dropped}", file=sys.stderr)


if __name__ == "__main__":
    main()
