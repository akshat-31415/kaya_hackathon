"""Input and Result for #20 negotiation_brief."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)
from kaya.specialists.bid_leveling.models import Result as BidLevelingResult


class Input(BaseModel):
    """The leveled bids to prepare negotiation for."""

    bid_leveling: BidLevelingResult = Field(description="Result of bid_leveling (#15)")


class BidderBrief(BaseModel):
    """Negotiation points for one bidder."""

    bidder: str = Field(description="Bidder name")
    asks: list[str] = Field(default_factory=list, description="What to ask for")
    leverage_points: list[str] = Field(default_factory=list, description="Facts that give leverage")
    evidence_ids: list[str] = Field(default_factory=list, description="Evidence ids")


class Result(BaseModel):
    """Negotiation brief."""

    per_bidder: list[BidderBrief] = Field(default_factory=list, description="One brief per bidder")
