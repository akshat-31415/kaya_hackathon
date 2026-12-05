"""Web research tools (plan.md section 8 item 13). Ordinary tools offered to the model; no provider-side tools.

- web_search(query, k): Tavily (basic depth) when TAVILY_API_KEY is set and under KAYA_MAX_SEARCHES this month,
  else DuckDuckGo (ddgs). Results are cached for 7 days under $KAYA_HOME/.cache/web/search/.
- web_fetch(url): only URLs that appeared in this run's search results or inputs. httpx first; on 403 or a
  JavaScript-only page, Tavily extract. Saves a snapshot {url, fetched_at, text} under
  $KAYA_HOME/.cache/web/pages/, registers it as a document (source_id url_<sha1(url)[:12]>) that grounding checks.
- Private profile: both raise OfflineMode (specialists then report web checks as not_run).
"""
from __future__ import annotations

import hashlib
import time
from typing import Any

from pydantic import BaseModel, Field

from kaya.engine import cache, config, ingest, ledger
from kaya.engine.profile import OfflineMode, is_private


def _ua() -> str:
    return config.settings().get("web", {}).get("user_agent", "kaya-procurement-agent/0.1 (research prototype)")


def url_source_id(url: str) -> str:
    """url_<sha1(url)[:12]>."""
    return "url_" + hashlib.sha1(url.encode()).hexdigest()[:12]


def web_search(query: str, k: int = 5, ctx: Any = None) -> list[dict]:
    """Search the web: [{title, url, snippet, engine}]. Cached for 7 days."""
    if is_private():
        raise OfflineMode("web search is disabled in the private profile")
    k = max(1, min(int(k), 10))
    key = cache.make_key(kind="search", query=query.strip().lower(), k=k)
    hit = cache.get(key, "web/search")
    days = float(config.settings().get("web", {}).get("search_cache_days", 7))
    if hit and time.time() - hit.get("ts", 0) < days * 86400:
        results = hit["results"]
    else:
        results = _search_live(query, k)
        cache.put(key, {"ts": time.time(), "query": query, "results": results}, "web/search")
        if ctx is not None:
            ctx.web_searches += 1
    if ctx is not None:
        ctx.allowed_urls.update(r["url"] for r in results if r.get("url"))
    return results


def _search_live(query: str, k: int) -> list[dict]:
    key = config.env("TAVILY_API_KEY")
    cap = config.env_int("KAYA_MAX_SEARCHES", int(config.settings().get("web", {}).get("max_searches", 800)))
    if key and ledger.searches_this_month("tavily") < (cap or 800):
        try:
            from tavily import TavilyClient

            res = TavilyClient(api_key=key).search(query=query, search_depth="basic", max_results=k,
                                                   include_raw_content=False)
            ledger.count_search("tavily")
            return [{"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("content", "")[:500],
                     "engine": "tavily"} for r in res.get("results", [])]
        except Exception as e:  # fall through to ddgs
            print(f"[kaya.web] tavily failed: {type(e).__name__}: {str(e)[:200]}", flush=True,
                  file=__import__("sys").stderr)
    from ddgs import DDGS

    res = list(DDGS().text(query, max_results=k))
    ledger.count_search("ddgs")
    return [{"title": r.get("title", ""), "url": r.get("href", ""), "snippet": (r.get("body") or "")[:500],
             "engine": "ddgs"} for r in res]


def web_fetch(url: str, ctx: Any = None) -> ingest.Document:
    """Fetch an allowed URL, save its snapshot and register it as a citable document."""
    if is_private():
        raise OfflineMode("web fetch is disabled in the private profile")
    if ctx is not None and url not in ctx.allowed_urls:
        raise PermissionError("web_fetch only accepts URLs from this run's search results or inputs")
    sid = url_source_id(url)
    snap = cache.get(sid, "web/pages")
    if snap is None:
        text = _fetch_text(url)
        snap = {"url": url, "fetched_at": ledger.now_iso(), "text": text}
        cache.put(sid, snap, "web/pages")
        if ctx is not None:
            ctx.pages_fetched += 1
    doc = ingest.text_document(snap["text"], sid, url, url, kind="web")
    doc.meta.update({"url": url, "fetched_at": snap["fetched_at"]})
    for u in doc.units:
        u.locator["url"] = url
    if ctx is not None:
        ctx.add_document(doc)
    else:
        ingest.register(doc)
    return doc


def _fetch_text(url: str) -> str:
    import httpx

    try:
        r = httpx.get(url, follow_redirects=True, timeout=20, headers={"User-Agent": _ua()})
        if r.status_code == 200:
            ctype = r.headers.get("content-type", "")
            if "pdf" in ctype or url.lower().endswith(".pdf"):
                import pymupdf

                pdf = pymupdf.open(stream=r.content, filetype="pdf")
                return "\n".join(f"[page {i + 1}]\n{p.get_text('text')}" for i, p in enumerate(pdf))
            text = ingest.html_to_text(r.text) if "html" in ctype or "<html" in r.text[:500].lower() else r.text
            if len(text.strip()) > 200:
                return text
        status = r.status_code
    except httpx.HTTPError as e:
        status = f"{type(e).__name__}"
    key = config.env("TAVILY_API_KEY")
    if key:
        from tavily import TavilyClient

        res = TavilyClient(api_key=key).extract(urls=[url])
        ledger.count_search("tavily")
        items = res.get("results", [])
        if items and items[0].get("raw_content"):
            return items[0]["raw_content"]
    raise RuntimeError(f"could not fetch {url} (status {status})")


# ------------------------------------------------------------------ tool wrappers

class WebSearchArgs(BaseModel):
    query: str = Field(description="Search query")
    k: int = Field(default=5, description="Number of results (max 10)")


class WebFetchArgs(BaseModel):
    url: str = Field(description="A URL from this run's search results or inputs")


def _tool_search(args: WebSearchArgs, ctx: Any) -> dict:
    try:
        return {"results": web_search(args.query, args.k, ctx)}
    except OfflineMode as e:
        return {"error": str(e), "status": "not_run"}


def _tool_fetch(args: WebFetchArgs, ctx: Any) -> dict:
    try:
        doc = web_fetch(args.url, ctx)
    except OfflineMode as e:
        return {"error": str(e), "status": "not_run"}
    units = ingest.select_units(doc, None, 6000)
    return {"source_id": doc.source_id, "url": args.url, "document": ingest.render_for_llm(doc, units)}


def _tools() -> dict:
    from kaya.engine.tools import Tool

    return {
        "web_search": Tool("web_search", "Search the web. Returns titles, URLs and snippets (snippets are not citable; "
                           "fetch a page to cite it).", WebSearchArgs, _tool_search),
        "web_fetch": Tool("web_fetch", "Fetch a page from the search results; returns its text with a source_id you "
                          "can cite (locator url).", WebFetchArgs, _tool_fetch),
    }


def get_tools() -> dict:
    """The web tools by name (built lazily to avoid an import cycle with tools.py)."""
    return _tools()
