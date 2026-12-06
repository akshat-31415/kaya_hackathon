"""Web gathering shared by #6, #7 and #30: search, fetch snapshots, and cite verbatim quotes from them.

Everything goes through kaya.engine.webtools (cache, ledger, private-profile guard). Nothing here writes a
vendor name or URL: names come from fetched page text, and a quote is cited only when it occurs in one unit
(chunk) of the saved snapshot, which is exactly what the grounding validator later checks.
"""
from __future__ import annotations

from dataclasses import dataclass

from kaya.engine import ingest, webtools
from kaya.engine.context import RunContext
from kaya.engine.grounding import quote_matches


@dataclass
class Page:
    """A fetched web page: its URL, title and snapshot document."""

    url: str
    title: str
    doc: ingest.Document

    @property
    def text(self) -> str:
        """The full snapshot text."""
        return self.doc.full_text()


def gather(ctx: RunContext, queries: list[str], max_pages: int, per_query: int = 5) -> tuple[list[Page], list[str]]:
    """Run the searches, fetch up to `max_pages` distinct result pages, return (pages, error messages).

    Search or fetch failures are returned as messages, never raised, so the caller can report "web search
    unavailable" or continue with the pages it did get.
    """
    errors: list[str] = []
    results: list[dict] = []
    seen: set[str] = set()
    for q in queries:
        try:
            for r in webtools.web_search(q, per_query, ctx):
                if r.get("url") and r["url"] not in seen:
                    seen.add(r["url"])
                    results.append(r)
        except Exception as e:  # OfflineMode, provider errors: report, do not stall
            errors.append(f"search failed ({type(e).__name__}: {str(e)[:120]})")
    pages: list[Page] = []
    for r in results:
        if len(pages) >= max_pages:
            break
        try:
            doc = webtools.web_fetch(r["url"], ctx)
        except Exception as e:
            errors.append(f"fetch failed for {r['url']} ({type(e).__name__})")
            continue
        pages.append(Page(url=r["url"], title=r.get("title") or r["url"], doc=doc))
    return pages, errors


def cite(ctx: RunContext, page: Page, quote: str) -> str | None:
    """Evidence id for `quote` when it occurs verbatim in one chunk of the page snapshot, else None."""
    q = (quote or "").strip()
    if len(q) < 15:
        return None
    for unit in page.doc.units:
        if quote_matches(q, unit.text)[0]:
            return ctx.add_evidence(page.doc.source_id, q[:500], {**unit.locator, "url": page.url}, page.title)
    return None


def render_pages(pages: list[Page], max_chars: int) -> str:
    """Pages as <page index=... url=...> blocks (text cut to max_chars) for the model."""
    out = []
    for i, p in enumerate(pages):
        out.append(f'<page index="{i}" url="{p.url}" title="{p.title}">\n{p.text[:max_chars]}\n</page>')
    return "\n".join(out)
