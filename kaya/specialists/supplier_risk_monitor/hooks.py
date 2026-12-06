"""#30 supplier_risk_monitor: recent risk events for named vendors, from fetched web pages only.

For each vendor (at most MAX_VENDORS) Python runs one news-style search and fetches up to 3 pages. One model call reads
the pages that name a vendor and proposes events (type, date, summary, verbatim quote). Python keeps an alert only
when the vendor name and the quote occur in the cited page, the quote names the vendor, the date is on or after
`since` and its year appears in the page (core.accept_alert). A vendor no fetched page names gets no alerts: a
fictional vendor can never produce one.
Statuses: no web -> needs_review "web research unavailable"; no alerts -> not_found; alerts -> engine decides.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.engine.context import Final, RunContext
from kaya.specialists.supplier_risk_monitor import core
from kaya.specialists.supplier_risk_monitor.models import Alert, Input, Result
from kaya.specialists.vendor_discovery import web
from kaya.specialists.vendor_discovery.core import name_in_text

MAX_VENDORS = 6
PAGE_CHARS = 4500
EVENTS = ("bankruptcy", "plant_outage", "strike", "recall", "acquisition", "sanction", "other")


class Event(BaseModel):
    """A risk event proposed from one page."""

    vendor: str = Field(description="The vendor name exactly as given in <vendor name=...>")
    page_index: int = Field(description="Index of the page, as in <page index=...>")
    event_type: Literal["bankruptcy", "plant_outage", "strike", "recall", "acquisition", "sanction", "other"]
    date: str = Field(description="Date of the event, YYYY-MM-DD, as stated in the page")
    summary: str = Field(description="One sentence")
    quote: str = Field(description="Verbatim fragment (at most 250 characters) that names the vendor and states the "
                                   "event")


class Events(BaseModel):
    """Events proposed from the pages."""

    events: list[Event] = Field(default_factory=list)


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """No web in the private profile: needs_review."""
    if ctx.profile == "private":
        return Final(result=Result(), status="needs_review", reason="web research unavailable in the private profile",
                     question="Run this specialist in the cloud profile to monitor vendor news.")
    if core.parse_date(inp.since) is None:
        return Final(result=Result(), status="needs_review", reason=f"`since` is not an ISO date: {inp.since!r}",
                     question="Which start date (YYYY-MM-DD) should the monitor use?")
    return {}


def run(inp: Input, ctx: RunContext) -> Final:
    """Search per vendor, read the pages once, verify every proposed alert in Python."""
    vendors = list(dict.fromkeys(v.strip() for v in inp.vendors if v and v.strip()))
    if len(vendors) > MAX_VENDORS:
        ctx.warn(f"only the first {MAX_VENDORS} of {len(vendors)} vendors were monitored")
        vendors = vendors[:MAX_VENDORS]
    pages_by_vendor: dict[str, list[web.Page]] = {}
    errors: list[str] = []
    fetched = 0
    for v in vendors:
        pages, errs = web.gather(ctx, [f'"{v}" news bankruptcy OR strike OR recall OR plant OR acquisition OR sanctions '
                                       f'since {inp.since[:4]}'], max_pages=3)
        errors += errs
        fetched += len(pages)
        pages_by_vendor[v] = [p for p in pages if name_in_text(v, p.text)]
    if not any(pages_by_vendor.values()):
        if fetched == 0 and errors:  # research itself failed; a few failed fetches alone do not
            return Final(result=Result(), status="needs_review", reason=f"web research unavailable ({errors[0]})",
                         question="Web research failed; retry later.")
        return Final(result=Result(), status="not_found",
                     reason="no fetched page names any of the vendors, so no alerts were produced")
    blocks, index = [], []
    for v, pages in pages_by_vendor.items():
        for p in pages:
            index.append((v, p))
    parts = [f'<vendor name="{v}"/>\n' + web.render_pages([p], PAGE_CHARS).replace('index="0"', f'index="{i}"')
             for i, (v, p) in enumerate(index)]
    user = ("\n".join(parts) + f"\n\nReport risk events dated on or after {inp.since} for the vendors named, from these "
            "pages only: bankruptcy or insolvency, plant outage or closure, strike or labor stoppage, product recall, "
            "acquisition or change of ownership, sanctions or debarment, other serious supply risk. Each event needs a "
            "date stated in the page, and a quote copied character for character that names the vendor. Each page "
            "belongs to the <vendor> block directly above it; report an event only for that vendor. Report nothing "
            'when there is nothing. Return JSON {"events": [{"vendor", "page_index", "event_type", "date", "summary", '
            '"quote"}]}.')
    resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}],
                   result_model=Events)
    if resp.parsed is None:
        return Final(result=Result(), status="needs_review", reason="model returned no answer",
                     question="The pages were fetched but the model gave no answer; please review manually.")
    alerts, findings = [], []
    for ev in resp.parsed.events:
        if not 0 <= ev.page_index < len(index):
            continue
        v, page = index[ev.page_index]
        if ev.vendor.strip().lower() != v.lower():
            ctx.warn(f"event for {ev.vendor!r} dropped: it cites a page fetched for {v!r}")
            continue
        ok, why = core.accept_alert(v, ev.date, inp.since, ev.quote, page.text)
        eid = web.cite(ctx, page, ev.quote) if ok else None
        if not (ok and eid):
            ctx.warn(f"alert for {v!r} dropped: {why or 'quote cannot be cited from one chunk of the page'}")
            continue
        alerts.append(Alert(vendor=v, event_type=ev.event_type, date=ev.date[:10], summary=ev.summary.strip(),
                            url=page.url, evidence_id=eid))
        findings.append(ctx.finding(f"{v}: {ev.event_type} on {ev.date[:10]}: {ev.summary.strip()}"[:480], [eid], 0.8,
                                    label=ev.event_type, entities=[v]))
    if not alerts:
        return Final(result=Result(), status="not_found",
                     reason=f"no verified risk event on or after {inp.since} in the fetched pages (a web search is "
                            "not exhaustive)")
    return Final(result=Result(alerts=alerts), findings=findings)
