"""P0 data downloads (plan.md 11.2/11.3). Idempotent: files already present are not fetched again.

Run from the worktree root:  $KAYA_HOME/.venv/bin/python scripts/download_data.py [step ...]
Steps: bls, ufgs, leadtime, cslb, names, sources.  Each step logs to stderr and failures never stop the others.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
PROC = ROOT / "data" / "processed"
UA = "kaya-procurement-agent/0.1 (research prototype)"
BLS_URL = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
BLS_SERIES = ["WPU1174", "WPU1175", "PCU335313335313", "PCU335311335311", "PCU335312335312",
              "WPU10260314", "WPU102502", "WPUIP2312301", "PCU333618333618"]
BLS_TITLES = {  # labels from plan.md 11.2 (series ids) and the NAICS industry names of the PCU codes
    "WPU1174": "PPI: Transformers and power regulators",
    "WPU1175": "PPI: Switchgear, switchboard, industrial controls equipment",
    "PCU335313335313": "PPI: Switchgear and switchboard apparatus manufacturing (NAICS 335313)",
    "PCU335311335311": "PPI: Power, distribution, and specialty transformer manufacturing (NAICS 335311)",
    "PCU335312335312": "PPI: Motor and generator manufacturing (NAICS 335312)",
    "WPU10260314": "PPI: Copper wire and cable",
    "WPU102502": "PPI: Copper and brass mill shapes",
    "WPUIP2312301": "PPI: Inputs to other nonresidential construction industries",
    "PCU333618333618": "PPI: Other engine equipment manufacturing (NAICS 333618)",
}
LEADTIME_PAGES = {
    "powermag_transformers_in_2026_2026-01-02.html":
        "https://powermag.com/transformers-in-2026-shortage-scramble-or-self-inflicted-crisis/",
    "woodmac_transformer_shortage_2024-04-02.html":
        "https://www.woodmac.com/link/0b3844ecff9f4be986bafa4a487c060a.aspx",
    "datacenterfrontier_generac_2025-04-10.html":
        "https://www.datacenterfrontier.com/energy/article/55281190/generac-sharpens-focus-on-data-center-power-with-scalable-diesel-and-natural-gas-generators",
    "capacity_two_year_generator_waits_2026-10-15.html":
        "https://capacityglobal.com/news/two-year-generator-waits-push-data-centre-builders-tp-procure/",
}


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def step_bls() -> None:
    """Fetch the 9 PPI series with BLS API v1 (max 10 years per query, so two queries) and write bls_series.json."""
    out = PROC / "bls_series.json"
    raw_dir = RAW / "indexes"
    raw_dir.mkdir(parents=True, exist_ok=True)
    spans = [(2015, 2024), (2025, 2026)]
    series: dict[str, dict] = {}
    for a, b in spans:
        raw = raw_dir / f"bls_ppi_{a}_{b}.json"
        if not raw.exists():
            try:
                r = httpx.post(BLS_URL, json={"seriesid": BLS_SERIES, "startyear": str(a), "endyear": str(b)},
                               headers={"User-Agent": UA}, timeout=60)
                r.raise_for_status()
                raw.write_text(r.text)
                log(f"bls {a}-{b}: fetched")
                time.sleep(2)
            except Exception as e:  # keep going
                log(f"bls {a}-{b}: FAILED {e}")
                continue
        d = json.loads(raw.read_text())
        if d.get("status") != "REQUEST_SUCCEEDED":
            log(f"bls {a}-{b}: status {d.get('status')} {d.get('message')}")
            raw.unlink()
            continue
        for s in d["Results"]["series"]:
            ent = series.setdefault(s["seriesID"], {"title": BLS_TITLES.get(s["seriesID"], s["seriesID"]), "points": {}})
            for p in s["data"]:
                if p["period"].startswith("M") and p["period"] != "M13":
                    try:
                        ent["points"][f"{p['year']}-{p['period'][1:]}"] = float(p["value"])
                    except ValueError:
                        pass  # '-' for unavailable
    for sid, ent in series.items():
        ent["points"] = [{"period": k, "value": v} for k, v in sorted(ent["points"].items())]
    if series:
        prev = json.loads(out.read_text())["fetched_at"] if out.exists() else now()  # keep the original fetch time
        out.write_text(json.dumps({"fetched_at": prev, "source_url": BLS_URL, "series": series}, indent=1))
        log(f"bls: wrote {len(series)} series, {sum(len(s['points']) for s in series.values())} points")


def step_ufgs() -> None:
    """Unzip the UFGS Division 26 zip into data/processed/ufgs_sec/."""
    dest = PROC / "ufgs_sec"
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(RAW / "specs" / "UFGS_DIVISION_26.zip") as z:
        for n in z.namelist():
            t = dest / Path(n).name
            if not t.exists():
                t.write_bytes(z.read(n))
    log(f"ufgs: {len(list(dest.glob('*.SEC')))} SEC files")


def step_leadtime() -> None:
    """Save the section 11.3 web pages as text with URL and fetch date (the quotes are checked against these)."""
    from bs4 import BeautifulSoup
    d = RAW / "leadtime"
    for name, url in LEADTIME_PAGES.items():
        out = d / (name.rsplit(".", 1)[0] + ".txt")
        if out.exists():
            continue
        try:
            r = httpx.get(url, follow_redirects=True, timeout=30, headers={"User-Agent": UA})
            r.raise_for_status()
            ct = r.headers.get("content-type", "")
            if "pdf" in ct:
                import pymupdf
                doc = pymupdf.open(stream=r.content, filetype="pdf")
                text = "\n".join(p.get_text("text") for p in doc)
            else:
                soup = BeautifulSoup(r.text, "html.parser")
                for t in soup(["script", "style", "nav", "footer", "header"]):
                    t.decompose()
                text = soup.get_text("\n")
                text = "\n".join(ln.strip() for ln in text.splitlines() if ln.strip())
            out.write_text(f"SOURCE_URL: {url}\nFINAL_URL: {r.url}\nFETCHED: {now()}\n\n{text}")
            log(f"leadtime: saved {out.name} ({len(text)} chars)")
        except Exception as e:
            log(f"leadtime: {name} FAILED {e}")
        time.sleep(3)


def step_cslb() -> None:
    """CSLB contractor list: one polite attempt; otherwise record not_run."""
    out = RAW / "lists" / "cslb_status.txt"
    if out.exists():
        return
    url = "https://www.cslb.ca.gov/OnlineServices/DataPortal/ContractorList"
    try:
        r = httpx.get(url, follow_redirects=True, timeout=30, headers={"User-Agent": UA})
        out.write_text(f"{now()} GET {url} -> HTTP {r.status_code}, {len(r.content)} bytes. "
                       "Page is a download form (select file, request); the files are not behind a direct link, so no bulk file was fetched. not_run\n")
    except Exception as e:
        out.write_text(f"{now()} GET {url} failed: {e}. not_run\n")
    log(f"cslb: {out.read_text().strip()}")


def step_sources() -> None:
    """Rewrite data/raw/SOURCES.md from data/raw/sources_meta.json (url and note per file) plus computed sha256."""
    meta = json.loads((ROOT / "scripts" / "sources_meta.json").read_text())
    rows = ["# Raw data sources", "",
            "Written by `scripts/download_data.py sources`. sha256 is computed from the file in this repo.", "",
            "| file | URL | fetched | sha256 | licence note |", "| --- | --- | --- | --- | --- |"]
    for f in sorted(p for p in RAW.rglob("*") if p.is_file() and p.name != "SOURCES.md"):
        rel = str(f.relative_to(RAW))
        m = meta.get(rel) or meta.get(rel.split("/")[0] + "/*") or {}
        rows.append(f"| {rel} | {m.get('url', 'see plan.md 11.1')} | {m.get('fetched', '2026-12-05')} | "
                    f"{sha256(f)} | {m.get('licence', 'see licence notes below')} |")
    rows += ["", "## Licence notes", "",
             "- US government works (UFGS, state DOT bid tabulations, BLS, OFAC, trade.gov, SEC, CISA/NIAC) are public domain.",
             "- Vendor data sheets (Cummins, Schneider, Generac, Kohler, Caterpillar dealer copy) are publicly downloadable. "
             "We use them for research evaluation only and do not redistribute them beyond this repository.",
             "- Wood Mackenzie / ACP, POWER, Data Center Frontier and Capacity pages: copyrighted by their publishers. "
             "We keep short quotes with the source URL for citation in a research prototype only.",
             "- Sites that block scripts (wbdg.org, eaton.com, vertiv.com, cat.com, osha.gov) were not scraped; cached copies were used."]
    (RAW / "SOURCES.md").write_text("\n".join(rows) + "\n")
    log(f"sources: {len(rows)} lines")


STEPS = {"bls": step_bls, "ufgs": step_ufgs, "leadtime": step_leadtime, "cslb": step_cslb, "sources": step_sources}


def main() -> None:
    chosen = sys.argv[1:] or list(STEPS)
    for s in chosen:
        try:
            STEPS[s]()
        except Exception as e:
            log(f"{s}: FAILED {e!r}")


if __name__ == "__main__":
    main()
