"""Input and Result for #5 lead_time_predictor.

Ambiguity note: the card's `category: Literal[...]` has no listed values, so `category` is a free string that the
engine checks against the lead-time reference table.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """The item to estimate a lead time for."""

    item: ItemRef = Field(description="The item")
    category: str | None = Field(default=None, description="Equipment category if known; otherwise inferred")
    region: str = Field(default="US", description="Delivery region")
    order_date: str = Field(description="Planned order date (ISO)")


class Result(BaseModel):
    """A lead-time range in weeks."""

    category: str | None = Field(default=None, description="Category the item was mapped to")
    p10_weeks: float | None = Field(default=None, description="10th percentile, weeks")
    p50_weeks: float | None = Field(default=None, description="Median, weeks")
    p90_weeks: float | None = Field(default=None, description="90th percentile, weeks")
    drivers: list[str] = Field(default_factory=list, description="Factors driving the lead time")
    data_points_used: int = Field(default=0, description="Number of reference rows used")
    as_of: str | None = Field(default=None, description="Date of the most recent source (ISO)")
    method: str | None = Field(default=None, description="How the range was built")
