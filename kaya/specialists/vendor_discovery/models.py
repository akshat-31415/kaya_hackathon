"""Input and Result for #6 vendor_discovery."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """What to find vendors for."""

    need: str = Field(description="What is needed, e.g. a product or trade and any constraint")
    category: str = Field(description="Product or trade category")
    region: str = Field(description="Region to search in")
    k: int = Field(default=10, description="Maximum number of vendors to return")
    exclude: list[str] = Field(default_factory=list, description="Vendor names to leave out")


class DiscoveredVendor(BaseModel):
    """A vendor found in a fetched web page."""

    name: str = Field(description="Vendor name as it appears in the fetched page")
    website: str | None = Field(default=None, description="Vendor website")
    location: str | None = Field(default=None, description="City, state or country")
    relevance_reason: str = Field(description="Why this vendor fits the need")
    evidence_ids: list[str] = Field(default_factory=list, description="Evidence ids of the supporting quotes")


class Result(BaseModel):
    """Discovered vendors."""

    vendors: list[DiscoveredVendor] = Field(default_factory=list, description="Vendors, best first")
