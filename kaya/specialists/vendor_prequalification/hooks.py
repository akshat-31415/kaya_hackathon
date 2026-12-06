"""#7 vendor_prequalification: a scorecard built by Python from real checks; the model only reads fetched web pages.

Checks (each row is pass | flag | fail | not_run; not_run never counts as a pass):
- sanctions / debarment: kaya.lookups.screening on OFAC SDN and the trade.gov CSL. Debarment = the CSL's debarment and
  denial lists (State Dept ITAR debarred, BIS Denied Persons); sanctions = every other list. Best score >= 95 fails,
  85 to under 95 flags, otherwise pass. SAM.gov exclusions are not available offline and are not covered.
- safety (OSHA): needs a DOL API key (DOL_API_KEY); this build has no OSHA client, so it is always not_run.
- license: needs the CSLB data file (not downloadable without a form); not_run when the file is absent.
- financial: from the SEC company facts cached under data/raw/filings, only for the company they cover; live EDGAR
  needs KAYA_CONTACT_EMAIL and is not implemented here, so every other company is not_run.
- adverse_news: one web search, up to 3 fetched pages; the model proposes items, Python keeps only those whose quote
  is verbatim (flag only for bankruptcy, fraud, sanction or safety violation; routine lawsuits, recalls and labor items are
  reported in the detail but pass) in a fetched page and names the vendor. No page naming the vendor -> not_run (and the vendor is
  "unidentified": it cannot pass, and the run goes to a person).
Overall and status rules live in core.py.
"""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from kaya.engine import config
from kaya.engine.context import Final, RunContext
from kaya.lookups import screening
from kaya.schemas import DocumentRef
from kaya.specialists.sanctions_debarment_screen import core as scr
from kaya.specialists.sanctions_debarment_screen.hooks import _evidence as list_row_evidence
from kaya.specialists.vendor_discovery import web
from kaya.specialists.vendor_discovery.core import core_name, name_in_text
from kaya.specialists.vendor_prequalification import core
from kaya.specialists.vendor_prequalification.models import Input, Result, ScorecardRow
from kaya.specialists.supplier_risk_monitor.core import quote_in_text

FILINGS_DIR = "data/raw/filings"
SEVERE_TOPICS = {"bankruptcy", "fraud", "sanction", "safety_violation"}
FACT_TAGS = {"net_income": "NetIncomeLoss", "equity": "StockholdersEquity", "assets": "Assets",
             "liabilities": "Liabilities"}


class AdverseItem(BaseModel):
    """One adverse item about the vendor found in a fetched page."""

    page_index: int = Field(description="Index of the page as given in <page index=...>")
    topic: Literal["lawsuit", "bankruptcy", "recall", "safety_violation", "fraud", "sanction", "labor", "other"]
    summary: str = Field(description="One sentence")
    quote: str = Field(description="Verbatim fragment (at most 250 characters) from the page that names the vendor and "
                                   "states the item")


class AdverseItems(BaseModel):
    """Adverse items found."""

    items: list[AdverseItem] = Field(default_factory=list)


TASK = (
    "List adverse items about the vendor named below that the fetched pages state: lawsuits, bankruptcy or "
    "insolvency, product recalls, safety or regulatory violations, fraud, sanctions, serious labor disputes.\n"
    "- Only items about THIS vendor (the quote must name it); ignore pages about other companies with similar names.\n"
    "- `quote` is copied character for character from the page and names the vendor; at most 250 characters.\n"
    "- Report nothing when the pages contain nothing adverse. Do not use outside knowledge.\n"
    'Return JSON {"items": [{"page_index", "topic", "summary", "quote"}]}.'
)


# ------------------------------------------------------------------ screening rows

def _screen(inp: Input) -> list:
    v = inp.vendor
    return scr.dedupe(screening.screen(v.name, threshold=scr.THRESHOLD, country=v.country))


def _screen_row(ctx: RunContext, check: str, matches: list) -> tuple[ScorecardRow, list]:
    """Row for sanctions or debarment from the screening matches that belong to this check."""
    mine = [m for m in matches if core.is_debarment_list(m.list_name) == (check == "debarment")]
    outcome = core.screening_outcome(m.score for m in mine)
    scope = ("the State Department ITAR debarred list and the BIS Denied Persons list (trade.gov CSL); SAM.gov "
             "exclusions are not covered" if check == "debarment"
             else "the OFAC SDN list and the other trade.gov CSL lists")
    if not mine:
        return ScorecardRow(check=check, outcome="pass", detail=f"no entry scored 85 or higher against {scope}"), []
    top = sorted(mine, key=lambda m: -m.score)[:3]
    eids = [e for e in (list_row_evidence(ctx, m) for m in top) if e]
    detail = "; ".join(f'"{m.matched_name}" on {m.list_name} (score {m.score}, programs {m.programs or "n/a"})'
                       for m in top)
    how = "strong match (score >= 95)" if outcome == "fail" else "borderline match (score 85 to under 95)"
    return ScorecardRow(check=check, outcome=outcome, detail=f"{how}: {detail}", evidence_ids=eids), top


# ------------------------------------------------------------------ financial (cached SEC files only)

def _cached_filing(root):  # yields (companyfacts dict, path)
    files = sorted((root / FILINGS_DIR).glob("sec_companyfacts_*.json")) if (root / FILINGS_DIR).is_dir() else []
    for f in files:
        try:
            yield json.loads(f.read_text(encoding="utf-8")), f
        except (OSError, ValueError):
            continue


def _latest_annual(facts: dict, tag: str) -> dict | None:
    """The 10-K full-year USD fact with the latest period end for one us-gaap tag."""
    rows = (((facts.get("facts") or {}).get("us-gaap") or {}).get(tag) or {}).get("units", {}).get("USD") or []
    rows = [r for r in rows if r.get("form") == "10-K" and r.get("fp") == "FY" and r.get("end")]
    return max(rows, key=lambda r: (r["end"], r.get("filed", ""))) if rows else None


def _raw_object(raw: str, fact: dict) -> str | None:
    """The fact's JSON object exactly as written in the file (for a verbatim quote), or None."""
    pat = re.compile(r'\{"end":"%s","val":%s,[^{}]*\}' % (re.escape(fact["end"]), re.escape(json.dumps(fact["val"]))))
    m = next((x for x in pat.finditer(raw) if f'"accn":"{fact.get("accn")}"' in x.group(0)), None)
    return m.group(0) if m else None


def _financial_row(ctx: RunContext, inp: Input) -> ScorecardRow:
    root = config.repo_root()
    for facts, path in _cached_filing(root):
        if core_name(facts.get("entityName", "")) != core_name(inp.vendor.name):
            continue
        figs, evid, period = {}, [], None
        doc = ctx.ingest(DocumentRef(path=str(path)))
        raw = path.read_text(encoding="utf-8")
        for key, tag in FACT_TAGS.items():
            fact = _latest_annual(facts, tag)
            if fact:
                figs[key] = float(fact["val"])
                period = max(period or "", fact["end"])
                obj = _raw_object(raw, fact)
                pos = raw.find(obj) if obj else -1
                if obj and pos >= 0:
                    evid.append(ctx.add_evidence(doc.source_id, obj, {"char_start": pos, "char_end": pos + len(obj)},
                                                 doc.title))
        figs["period"] = period
        outcome, detail = core.financial_outcome(figs)
        return ScorecardRow(check="financial", outcome=outcome,
                            detail=f"{facts.get('entityName')} (SEC company facts cached in this repository): {detail}",
                            evidence_ids=evid)
    why = "KAYA_CONTACT_EMAIL is set but live EDGAR lookup is not implemented in this build" \
        if config.env("KAYA_CONTACT_EMAIL") else \
        "no cached SEC filing covers this company and live EDGAR needs KAYA_CONTACT_EMAIL"
    return ScorecardRow(check="financial", outcome="not_run", detail=why)


def _license_row(inp: Input) -> ScorecardRow:
    lists = config.repo_root() / "data" / "raw" / "lists"
    if not any(lists.glob("cslb*.csv")):
        return ScorecardRow(check="license", outcome="not_run",
                            detail="the CSLB contractor license data file is not available (it is only downloadable "
                                   "through a web form, see data/raw/lists/cslb_status.txt)")
    return ScorecardRow(check="license", outcome="not_run",
                        detail="a CSLB data file exists but license matching is not implemented in this build")


def _safety_row() -> ScorecardRow:
    if not config.env("DOL_API_KEY"):
        return ScorecardRow(check="safety", outcome="not_run",
                            detail="OSHA inspection data needs a DOL API key (DOL_API_KEY is not set)")
    return ScorecardRow(check="safety", outcome="not_run",
                        detail="a DOL API key is set but the OSHA lookup is not implemented in this build")


# ------------------------------------------------------------------ web: identification and adverse news

def _web(ctx: RunContext, inp: Input, want_news: bool) -> tuple[ScorecardRow | None, bool | None]:
    """One search and up to three fetched pages. Returns (adverse_news row or None, identified or None=unknown)."""
    name = inp.vendor.name
    if ctx.profile == "private":
        row = ScorecardRow(check="adverse_news", outcome="not_run", detail="web research is unavailable in the private "
                                                                              "profile")
        return (row if want_news else None), None
    pages, errors = web.gather(ctx, [f'"{name}" company news lawsuit bankruptcy recall violation'], max_pages=3)
    if not pages:
        row = ScorecardRow(check="adverse_news", outcome="not_run",
                           detail="web research returned no usable pages" + (f" ({errors[0]})" if errors else ""))
        return (row if want_news else None), None
    named = [p for p in pages if name_in_text(name, p.text)]
    identified = bool(named)
    if not named:
        row = ScorecardRow(check="adverse_news", outcome="not_run",
                           detail=f"none of the {len(pages)} fetched pages mentions the vendor name, so no web "
                                  "presence could be confirmed")
        return (row if want_news else None), False
    if not want_news:
        return None, True
    user = (f'<vendor name="{name}"/>\n' + web.render_pages(named, 6000) + "\n\n" + TASK)
    resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}],
                   result_model=AdverseItems, role="light", effort="low")
    kept = []
    for it in (resp.parsed.items if resp.parsed else []):
        if not 0 <= it.page_index < len(named):
            continue
        page = named[it.page_index]
        if not (name_in_text(name, it.quote) and quote_in_text(it.quote, page.text)):
            continue
        eid = web.cite(ctx, page, it.quote)
        if eid:
            kept.append((it, eid, page))
    if resp.parsed is None:
        return ScorecardRow(check="adverse_news", outcome="not_run", detail="the model returned no answer"), True
    if not kept:
        return ScorecardRow(check="adverse_news", outcome="pass",
                            detail=f"no adverse item about the vendor in {len(named)} fetched page(s); a web search "
                                   "is not exhaustive"), True
    severe = [k for k in kept if k[0].topic in SEVERE_TOPICS]
    shown = severe or kept
    detail = "; ".join(f"{it.topic}: {it.summary} ({page.url})" for it, _, page in shown[:3])
    if not severe:
        # lawsuits, recalls and labor disputes are routine for large companies: reported, but they do not flag
        return ScorecardRow(check="adverse_news", outcome="pass",
                            detail="only routine items found (no bankruptcy, fraud, sanction or safety violation): "
                                   + detail, evidence_ids=[e for _, e, _ in shown[:3]]), True
    return ScorecardRow(check="adverse_news", outcome="flag", detail=detail,
                        evidence_ids=[e for _, e, _ in shown[:3]]), True


# ------------------------------------------------------------------ run

def run(inp: Input, ctx: RunContext) -> Final:
    """Build the scorecard, then the overall outcome and the status."""
    checks = [c for c in core.CHECKS if c in set(inp.checks)] or list(core.CHECKS)
    rows: dict[str, ScorecardRow] = {}
    if "sanctions" in checks or "debarment" in checks:
        matches = _screen(inp)
        for c in ("sanctions", "debarment"):
            if c in checks:
                rows[c], _ = _screen_row(ctx, c, matches)
    if "safety" in checks:
        rows["safety"] = _safety_row()
    if "license" in checks:
        rows["license"] = _license_row(inp)
    if "financial" in checks:
        rows["financial"] = _financial_row(ctx, inp)
    news, identified = _web(ctx, inp, "adverse_news" in checks)
    if news is not None:
        rows["adverse_news"] = news
    card = [rows[c] for c in checks if c in rows]
    dicts = [r.model_dump() for r in card]
    overall = core.overall(dicts, identified)
    reasons = [f"{r.check}: {r.outcome}: {r.detail}" for r in card if r.outcome != "pass"]
    if identified is False:
        reasons.append("the vendor name could not be found on any fetched web page, so the vendor is unverified")
    if identified is None and ctx.profile == "private":
        reasons.append("vendor existence was not verified (no web access in the private profile)")
    findings = [ctx.finding(f"{r.check}: {r.outcome} for {inp.vendor.name}: {r.detail}"[:480], r.evidence_ids, 0.9,
                            label=r.outcome, entities=[inp.vendor.name]) for r in card if r.evidence_ids]
    result = Result(scorecard=card, overall=overall, reasons=reasons)
    if core.needs_review(dicts, identified):
        n = core.not_run_count(dicts)
        return Final(result=result, findings=findings, status="needs_review", confidence=0.6,
                     reason=(f"{n} check(s) did not run" if n >= 2 else "the vendor could not be verified")
                     + "; not_run never counts as pass",
                     question="Which of the checks that did not run (" + ", ".join(r.check for r in card
                              if r.outcome == "not_run") + ") should be completed manually?")
    return Final(result=result, findings=findings, confidence=0.9)
