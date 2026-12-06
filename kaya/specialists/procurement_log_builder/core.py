"""Deterministic core of #4 procurement_log_builder: order-by date math and status."""
from __future__ import annotations

from datetime import date, timedelta

LONG_LEAD_WEEKS = 26.0  # policy: an item is long-lead when its P50 lead time is at least 26 weeks (about 6 months)


def parse_date(s: str) -> date:
    """Parse an ISO date (YYYY-MM-DD), ignoring any time part."""
    return date.fromisoformat(s.strip()[:10])


def weeks_to_days(weeks: float) -> int:
    """Whole days in a number of weeks (rounded half up)."""
    return int(weeks * 7 + 0.5)


def order_by(need_by: str, lead_weeks: float, review_days: int, shipping_days: int) -> str:
    """Latest order date: need_by minus lead time, review and shipping days."""
    d = parse_date(need_by) - timedelta(days=weeks_to_days(lead_weeks) + review_days + shipping_days)
    return d.isoformat()


def status_for(order_p50: str, order_p90: str, today: str) -> str:
    """late: P50 order-by already passed; at_risk: only the P90 order-by has passed; else on_track."""
    t = parse_date(today)
    if parse_date(order_p50) < t:
        return "late"
    if parse_date(order_p90) < t:
        return "at_risk"
    return "on_track"


def build_entry(item_key: str, need_by: str, p50_weeks: float, p90_weeks: float, review_days: int,
                shipping_days: int, today: str) -> dict:
    """One log row as a dict (LogEntry fields)."""
    o50 = order_by(need_by, p50_weeks, review_days, shipping_days)
    o90 = order_by(need_by, p90_weeks, review_days, shipping_days)
    return {
        "item_key": item_key, "need_by": need_by, "order_by_p50": o50, "order_by_p90": o90,
        "days_of_float_today": (parse_date(o50) - parse_date(today)).days,
        "long_lead": p50_weeks >= LONG_LEAD_WEEKS, "status": status_for(o50, o90, today),
    }
