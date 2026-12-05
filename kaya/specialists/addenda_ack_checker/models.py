"""Input and Result for #14 addenda_ack_checker."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Addendum(BaseModel):
    """An issued addendum."""

    number: int = Field(description="Addendum number")
    date: str | None = Field(default=None, description="Issue date (ISO)")
    title: str | None = Field(default=None, description="Addendum title")


class Input(BaseModel):
    """Bids and the addenda issued."""

    bids: list[DocumentRef] = Field(description="Bid documents")
    addenda: list[Addendum] = Field(description="Addenda issued")


class BidAck(BaseModel):
    """Acknowledgement status of one bid."""

    bidder: str = Field(description="Bidder name")
    acknowledged: list[int] = Field(default_factory=list, description="Addendum numbers acknowledged")
    missing: list[int] = Field(default_factory=list, description="Addendum numbers not acknowledged")
    evidence_ids: list[str] = Field(default_factory=list, description="Evidence ids")


class Result(BaseModel):
    """Addenda acknowledgement per bid."""

    per_bid: list[BidAck] = Field(default_factory=list, description="One row per bid")
