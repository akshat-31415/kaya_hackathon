"""Input and Result for #23 quote_po_reconciler."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """A vendor quote and the PO issued against it."""

    quote_doc: DocumentRef = Field(description="The quote")
    po_doc: DocumentRef = Field(description="The purchase order")


class Mismatch(BaseModel):
    """A difference between quote and PO."""

    field: Literal["qty", "unit_price", "extended", "model", "delivery_date", "payment_terms", "incoterms"] = Field(
        description="Which field differs"
    )
    quote_value: str | None = Field(default=None, description="Value in the quote")
    po_value: str | None = Field(default=None, description="Value in the PO")
    line_keys: list[str] = Field(default_factory=list, description="Item keys of the lines affected")
    evidence_ids: list[str] = Field(default_factory=list, description="Evidence ids (quote and PO)")


class Result(BaseModel):
    """Mismatches found."""

    mismatches: list[Mismatch] = Field(default_factory=list, description="Differences between quote and PO")
