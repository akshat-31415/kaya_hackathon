"""Deterministic core of #30 supplier_risk_monitor: which model-proposed alerts survive (pure Python)."""
from __future__ import annotations

from datetime import date

from kaya.specialists.vendor_discovery.core import name_in_text, norm


def parse_date(s: str | None) -> date | None:
    """ISO date (YYYY-MM-DD, or longer starting with it) or None."""
    try:
        return date.fromisoformat((s or "").strip()[:10])
    except ValueError:
        return None


def on_or_after(event_date: str | None, since: str) -> bool:
    """True when the event date parses and is on or after `since`. A missing or unparsable date is not accepted."""
    d, s = parse_date(event_date), parse_date(since)
    return bool(d and s and d >= s)


def quote_in_text(quote: str, text: str) -> bool:
    """The quote occurs in the page text after normalising case, punctuation and whitespace."""
    q = norm(quote)
    return len(q) >= 20 and q in norm(text)


def accept_alert(vendor: str, event_date: str | None, since: str, quote: str, page_text: str) -> tuple[bool, str]:
    """Check one proposed alert against its page: vendor named, quote verbatim, date not before `since`."""
    if not name_in_text(vendor, page_text):
        return False, "vendor name does not appear in the cited page"
    if not quote_in_text(quote, page_text):
        return False, "quote not found in the cited page"
    if not name_in_text(vendor, quote):
        return False, "the quote does not name the vendor"
    if not on_or_after(event_date, since):
        return False, "event date missing or before the requested start date"
    if str(parse_date(event_date).year) not in page_text:
        return False, "the event year does not appear anywhere in the cited page"
    return True, ""
