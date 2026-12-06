"""Test helper: replace web.gather with fixed pages (no network), registering them like webtools.web_fetch does."""
from __future__ import annotations

from kaya.engine import ingest
from kaya.specialists.vendor_discovery.web import Page


def pages_gather(pages: list[tuple[str, str, str]], errors: list[str] | None = None):
    """A gather() replacement returning Pages built from (url, title, text) triples."""
    def gather(ctx, queries, max_pages, per_query=5):
        out = []
        for i, (url, title, text) in enumerate(pages[:max_pages]):
            doc = ingest.text_document(text, f"url_test{i:02d}", url, url, kind="web")
            doc.meta.update({"url": url})
            for u in doc.units:
                u.locator["url"] = url
            ctx.add_document(doc)
            out.append(Page(url=url, title=title, doc=doc))
        return out, list(errors or [])
    return gather
