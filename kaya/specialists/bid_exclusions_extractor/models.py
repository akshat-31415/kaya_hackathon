"""Input and Result for #16 bid_exclusions_extractor."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """A bid to read."""

    bid_doc: DocumentRef = Field(description="The bid document")


class ExclusionItem(BaseModel):
    """An exclusion, qualification or condition stated in a bid."""

    type: Literal["exclusion", "clarification", "condition", "assumption", "alternate", "validity"] = Field(
        description="Kind of statement"
    )
    text: str = Field(description="The statement, close to the bid's wording")
    affects: str | None = Field(default=None, description="Scope item or area affected")
    evidence_id: str | None = Field(default=None, description="Envelope evidence id")


class Result(BaseModel):
    """Exclusions and qualifications of one bid."""

    bidder: str | None = Field(default=None, description="Bidder name")
    items: list[ExclusionItem] = Field(default_factory=list, description="Statements found")
