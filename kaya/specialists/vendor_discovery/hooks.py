"""#6 vendor_discovery: web search, fetched snapshots, one extraction call, Python verification.

prepare: the private profile has no web, so finish with needs_review "web search unavailable".
run: Python builds two search queries from the need, category and region and fetches up to MAX_PAGES result pages; the
    model reads the page texts and proposes vendors that meet the need, each with a verbatim quote naming the vendor.
    Python keeps a vendor only when its name occurs in the fetched page it cites and the quote is verbatim in that
    snapshot (so grounding can verify it); it then drops excluded names, merges duplicates by website domain, ranks by
    the number of fetched pages that name the vendor, and cuts to k.
Statuses: no web -> needs_review "web search unavailable"; pages but no qualifying vendor -> not_found.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.engine.context import Final, RunContext
from kaya.specialists.supplier_risk_monitor.core import quote_in_text
from kaya.specialists.vendor_discovery import core, web
from kaya.specialists.vendor_discovery.models import DiscoveredVendor, Input, Result

MAX_PAGES = 8
PAGE_CHARS = 5000
UNAVAILABLE = "web search unavailable"


class Proposed(BaseModel):
    """A vendor the model found in one page."""

    page_index: int = Field(description="Index of the page, as in <page index=...>")
    name: str = Field(description="Company name exactly as written in the page")
    website: str | None = Field(default=None, description="The company's own website if the page shows it")
    location: str | None = Field(default=None, description="City, state or country stated in the page")
    meets_need: Literal["yes", "partial", "no"] = Field(
        description="yes only when the page shows the company provides what is needed in the stated region/constraint")
    relevance_reason: str = Field(description="One sentence on how the page shows it fits the need")
    quote: str = Field(description="Verbatim fragment of the page (at most 250 characters) that names the company "
                                   "and shows what it provides")
    relevance: float = Field(description="0 to 1 fit with the need")


class Proposals(BaseModel):
    """Vendors proposed from the pages."""

    vendors: list[Proposed] = Field(default_factory=list)


def _queries(inp: Input) -> list[str]:
    return [f"{inp.need} {inp.region}", f"{inp.category} plant facility location {inp.region}"]


def _task(inp: Input) -> str:
    ex = f"\nNever include these companies: {', '.join(inp.exclude)}." if inp.exclude else ""
    return (
        f"Need: {inp.need}\nCategory: {inp.category}\nRegion: {inp.region}\n\n"
        "From the pages above only, list companies that provide what is needed.\n"
        "- A company counts only if its name is written in a page and the page shows it provides the need. Use the "
        "name exactly as written there.\n"
        "- `meets_need` = yes only when every stated attribute (product, rating, certification, role) AND the requested "
        "region are supported by the page text: a company whose page does not state a location inside the region is "
        "partial, never yes. Use partial when some are missing and no when the page contradicts or never "
        "mentions the key attribute. If the need as a whole looks impossible or not offered anywhere in the pages, "
        "return an empty list.\n"
        "- Skip directories, marketplaces, news sites, associations and the search site itself unless they are the "
        "vendor. Skip resellers when the need is for a manufacturer, and the reverse.\n"
        "- `quote` is copied character for character from the page, names the company, and is at most 250 characters.\n"
        "- `website` only if the page text shows the company's own site; otherwise null. Never guess a URL."
        f"{ex}\nReturn JSON {{\"vendors\": [{{...}}]}}."
    )


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """No web in the private profile: needs_review."""
    if ctx.profile == "private":
        return Final(result=Result(), status="needs_review", reason=f"{UNAVAILABLE} in the private profile",
                     question="Run this specialist in the cloud profile, or supply vendor candidates by another route.")
    return {}


def run(inp: Input, ctx: RunContext) -> Final:
    """Search, fetch, extract, verify, rank."""
    pages, errors = web.gather(ctx, _queries(inp), MAX_PAGES)
    if not pages:
        if errors:
            return Final(result=Result(), status="needs_review", reason=f"{UNAVAILABLE} ({errors[0]})",
                         question="Web research failed; retry later or search manually for this need.")
        return Final(result=Result(), status="not_found", reason="the searches returned no pages for this need",
                     question=None)
    user = web.render_pages(pages, PAGE_CHARS) + "\n\n" + _task(inp)
    resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}],
                   result_model=Proposals)
    if resp.parsed is None:
        return Final(result=Result(), status="needs_review", reason="model returned no answer",
                     question="The pages were fetched but the model gave no answer; please review manually.")
    cands: list[core.Candidate] = []
    for p in resp.parsed.vendors:
        if p.meets_need != "yes" or not 0 <= p.page_index < len(pages):
            continue
        page = pages[p.page_index]
        if not (core.name_in_text(p.name, page.text) and core.name_in_text(p.name, p.quote)
                and quote_in_text(p.quote, page.text)):
            ctx.warn(f"candidate {p.name!r} dropped: name or quote not found in the cited page")
            continue
        surface = core.surface_name(p.name, p.quote)
        eid = web.cite(ctx, page, p.quote)
        if not (eid and surface):
            continue
        p.name = surface
        site = p.website if p.website and core.domain_of(p.website) and core.domain_of(p.website) in page.text.lower() \
            else (page.url if core.domain_of(page.url) and core.core_name(p.name).split()[0]
                  in (core.domain_of(page.url) or "") else None)
        mentions = sum(1 for q in pages if core.name_in_text(p.name, q.text))
        hit = core.in_region(f"{p.location or ''} {p.quote}", inp.region)
        cands.append(core.Candidate(p.name.strip(), site, (p.location or None), p.relevance_reason.strip(), [eid],
                                    mentions, max(0.0, min(1.0, p.relevance)), hit))
    ranked = core.rank(core.dedupe(cands, inp.exclude), inp.k)
    if not ranked:
        return Final(result=Result(), status="not_found",
                     reason=f"{len(pages)} fetched page(s) named no company that clearly meets the need")
    vendors, findings = [], []
    for c in ranked:
        vendors.append(DiscoveredVendor(name=c.name, website=c.website, location=c.location,
                                        relevance_reason=c.reason, evidence_ids=c.evidence_ids))
        findings.append(ctx.finding(f"{c.name}: {c.reason}"[:480], c.evidence_ids, round(0.6 + 0.3 * c.relevance, 2),
                                    label="vendor", entities=[c.name]))
    return Final(result=Result(vendors=vendors), findings=findings)
