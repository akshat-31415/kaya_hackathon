"""Input and Result for #15 bid_leveling."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)
from kaya.specialists.bid_exclusions_extractor.models import Result as ExclusionsResult
from kaya.specialists.bid_math_checker.models import MathError

BidStatus = Literal["included", "excluded", "not_mentioned", "alternate", "qualified"]


class Package(BaseModel):
    """The procurement package being leveled."""

    name: str = Field(description="Package name")
    scope_items: list[ItemRef] = Field(description="Common scope items every bid is leveled against")


class Input(BaseModel):
    """Bids to level against a common scope."""

    package: Package = Field(description="The package and its scope items")
    bids: list[DocumentRef] = Field(description="2-10 bid documents")
    currency: str = Field(default="USD", description="ISO currency code")


class Cell(BaseModel):
    """One bidder's treatment of one scope item."""

    bidder: str = Field(description="Bidder name")
    status: BidStatus = Field(description="How the bid treats the item")
    price: float | None = Field(default=None, description="Price for the item, if given")
    evidence_id: str | None = Field(default=None, description="Envelope evidence id")


class MatrixRow(BaseModel):
    """One scope item across all bidders."""

    item_key: str = Field(description="Scope item key")
    cells: list[Cell] = Field(default_factory=list, description="One cell per bidder")


class Adjustment(BaseModel):
    """A price adjustment applied to level a bid."""

    bidder: str = Field(description="Bidder name")
    item_key: str = Field(description="Scope item key")
    amount: float = Field(description="Amount added to the bid")
    basis: str = Field(description="How the amount was set, e.g. median of other bidders")


class BidderTotal(BaseModel):
    """A total per bidder."""

    bidder: str = Field(description="Bidder name")
    total: float | None = Field(default=None, description="Total; null if not computable")


class Recommendation(BaseModel):
    """The recommended award."""

    bidder: str | None = Field(default=None, description="Recommended bidder, or null if undecided")
    reasons: list[str] = Field(default_factory=list, description="Reasons, citing evidence")
    risks: list[str] = Field(default_factory=list, description="Risks of the recommendation")


class Result(BaseModel):
    """The leveled bid comparison."""

    bidders: list[str] = Field(default_factory=list, description="Bidder names")
    matrix: list[MatrixRow] = Field(default_factory=list, description="Scope item by bidder matrix")
    exclusions: list[ExclusionsResult] = Field(default_factory=list, description="Exclusions per bidder (#16 results)")
    math_errors: list[MathError] = Field(default_factory=list, description="Arithmetic errors found (#17)")
    adjustments: list[Adjustment] = Field(default_factory=list, description="Adjustments applied")
    base_totals: list[BidderTotal] = Field(default_factory=list, description="Totals before leveling")
    leveled_totals: list[BidderTotal] = Field(default_factory=list, description="Totals after leveling")
    recommendation: Recommendation = Field(default_factory=Recommendation, description="Recommended award")
