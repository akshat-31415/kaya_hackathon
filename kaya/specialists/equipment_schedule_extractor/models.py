"""Input and Result for #3 equipment_schedule_extractor."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """A document containing an equipment schedule."""

    doc: DocumentRef = Field(description="PDF or XLSX with a schedule table")


class ScheduleItem(ItemRef):
    """An equipment item with its location."""

    location: str | None = Field(default=None, description="Room, area or building where the item goes")


class Result(BaseModel):
    """Items read from the schedule."""

    items: list[ScheduleItem] = Field(default_factory=list, description="Scheduled equipment")
