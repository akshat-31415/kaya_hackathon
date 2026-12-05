"""Input and Result for #28 invoice_three_way_match.

Ambiguity note: the card's `discrepancies: [...]` is a flat `Discrepancy` model with a `kind` enum chosen here.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class ReceiptLine(BaseModel):
    """Quantity received on one PO line."""

    po_line: str = Field(description="PO line")
    qty_received: float = Field(description="Quantity received")


class Receipt(BaseModel):
    """Goods receipt."""

    lines: list[ReceiptLine] = Field(default_factory=list, description="Received quantities")


class Input(BaseModel):
    """Invoice, PO and receipt to match."""

    invoice_doc: DocumentRef = Field(description="The invoice")
    po: PurchaseOrder = Field(description="The purchase order")
    receipt: Receipt = Field(description="What was received")


class Discrepancy(BaseModel):
    """A difference between invoice, PO and receipt."""

    kind: Literal[
        "qty_over_received", "price_mismatch", "unreceived_line", "unknown_line",
        "extension_error", "total_error", "other",
    ] = Field(description="Kind of discrepancy")
    po_line: str | None = Field(default=None, description="PO line affected")
    expected: str | None = Field(default=None, description="Expected value")
    found: str | None = Field(default=None, description="Value on the invoice")
    note: str | None = Field(default=None, description="Short explanation")
    evidence_id: str | None = Field(default=None, description="Envelope evidence id")


class Result(BaseModel):
    """Three-way match outcome."""

    discrepancies: list[Discrepancy] = Field(default_factory=list, description="Differences found")
    approve: bool = Field(description="True only when there are no discrepancies")
