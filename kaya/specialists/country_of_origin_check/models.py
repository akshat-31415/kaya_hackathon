"""Input and Result for #11 country_of_origin_check."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """A product and documents that may state its origin."""

    product: ItemRef = Field(description="The product")
    docs: list[DocumentRef] = Field(description="Documents to read")


class Result(BaseModel):
    """Country-of-origin finding."""

    origin: str | None = Field(default=None, description="Country of origin as stated, or null if not stated")
    domestic_content_claim: str | None = Field(default=None, description="Domestic-content claim as quoted, if any")
    evidence_ids: list[str] = Field(default_factory=list, description="Evidence ids")
