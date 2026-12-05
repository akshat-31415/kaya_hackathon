"""Input and Result for #17 bid_math_checker.

Ambiguity note: the card gives two alternative inputs; both are optional lists and at least one must be non-empty.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """Bids (documents) or already-extracted lines to check."""

    bids: list[DocumentRef] = Field(default_factory=list, description="Bid documents with price tables")
    lines: list[BidLine] = Field(default_factory=list, description="Extracted bid lines, used instead of bids")


class MathError(BaseModel):
    """One arithmetic error or anomaly."""

    bidder: str = Field(description="Bidder name")
    line_no: str | None = Field(default=None, description="Line number; null for whole-bid sum errors")
    kind: Literal["extension", "sum", "unit_mismatch", "unbalanced", "outlier"] = Field(description="Error kind")
    expected: float | None = Field(default=None, description="Value recomputed in Python")
    found: float | None = Field(default=None, description="Value stated in the bid")
    evidence_id: str | None = Field(default=None, description="Envelope evidence id")


class Result(BaseModel):
    """Errors found."""

    errors: list[MathError] = Field(default_factory=list, description="Errors and anomalies")
