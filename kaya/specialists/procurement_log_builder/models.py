"""Input and Result for #4 procurement_log_builder.

Ambiguity note: `today` is an added optional input so date math is reproducible; it defaults to the run date.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class ProcurementItem(ItemRef):
    """An item to procure, with its need date or schedule activity."""

    need_on_site_date: str | None = Field(default=None, description="Need-on-site date (ISO)")
    activity_id: str | None = Field(default=None, description="Schedule activity that needs the item")


class Input(BaseModel):
    """Items, schedule and lead times to build the procurement log from."""

    items: list[ProcurementItem] = Field(description="Items to procure")
    schedule: DocumentRef | None = Field(default=None, description="Schedule giving need dates by activity")
    lead_times: list[LeadTimeEstimate] | None = Field(default=None, description="Known lead-time estimates")
    submittal_review_days: int = Field(default=14, description="Days allowed for submittal review")
    shipping_days: int = Field(default=14, description="Days allowed for shipping")
    today: str | None = Field(default=None, description="Date for float calculation (ISO); defaults to today")


class LogEntry(BaseModel):
    """One procurement log row."""

    item_key: str = Field(description="Join key of the item")
    need_by: str | None = Field(default=None, description="Need-on-site date (ISO)")
    order_by_p50: str | None = Field(default=None, description="Latest order date using the P50 lead time (ISO)")
    order_by_p90: str | None = Field(default=None, description="Latest order date using the P90 lead time (ISO)")
    days_of_float_today: int | None = Field(default=None, description="Days between today and order_by_p50")
    long_lead: bool = Field(default=False, description="True when the item is long-lead")
    status: Literal["on_track", "at_risk", "late"] = Field(description="Procurement status")


class Result(BaseModel):
    """The procurement log."""

    log: list[LogEntry] = Field(default_factory=list, description="One row per item")
