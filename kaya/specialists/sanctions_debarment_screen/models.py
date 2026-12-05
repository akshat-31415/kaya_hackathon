"""Input and Result for #8 sanctions_debarment_screen."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """Names to screen against sanctions and debarment lists."""

    names: list[str] = Field(description="Company or person names to screen")
    countries: list[str] | None = Field(default=None, description="Optional countries, to help adjudicate borderline matches")


class Match(BaseModel):
    """A list entry that matches a queried name."""

    query: str = Field(description="The name that was screened")
    list_name: str = Field(description="The list that holds the entry")
    matched_name: str = Field(description="Name on the list")
    score: float = Field(description="Match score 0-100")
    entry_id: str | None = Field(default=None, description="Entry id on the list")
    programs: list[str] = Field(default_factory=list, description="Sanctions programs or debarment bases")
    country: str | None = Field(default=None, description="Country on the entry")
    evidence_id: str | None = Field(default=None, description="Envelope evidence id")


class Result(BaseModel):
    """Screening result."""

    matches: list[Match] = Field(default_factory=list, description="Matches with score at least 85")
    clear: list[str] = Field(default_factory=list, description="Queried names with no match")
