"""Input and Result for #30 supplier_risk_monitor."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """Vendors to watch."""

    vendors: list[str] = Field(description="Vendor names")
    since: str = Field(description="Only events on or after this date (ISO)")


class Alert(BaseModel):
    """A risk event for a vendor."""

    vendor: str = Field(description="Vendor name")
    event_type: Literal["bankruptcy", "plant_outage", "strike", "recall", "acquisition", "sanction", "other"] = Field(
        description="Kind of event"
    )
    date: str | None = Field(default=None, description="Event date (ISO)")
    summary: str = Field(description="One-sentence summary")
    url: str = Field(description="Source URL")
    evidence_id: str | None = Field(default=None, description="Envelope evidence id")


class Result(BaseModel):
    """Alerts found."""

    alerts: list[Alert] = Field(default_factory=list, description="Events found; none for an unknown vendor")
