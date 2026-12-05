"""Input and Result for #27 delivery_document_matcher."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """A delivery document and the POs to match it to."""

    delivery_doc: DocumentRef = Field(description="Delivery ticket or packing list (PDF or PNG)")
    pos: list[PurchaseOrder] = Field(description="Open purchase orders")


class MatchedLine(BaseModel):
    """One delivery line matched to a PO line."""

    doc_line: str = Field(description="Line number or label on the delivery document")
    po_number: str | None = Field(default=None, description="Matched PO number")
    po_line: str | None = Field(default=None, description="Matched PO line")
    status: Literal["match", "qty_mismatch", "model_mismatch", "rating_mismatch", "unknown_item"] = Field(
        description="Match outcome"
    )
    evidence_id: str | None = Field(default=None, description="Envelope evidence id")


class Result(BaseModel):
    """Matching result."""

    lines: list[MatchedLine] = Field(default_factory=list, description="One entry per delivery line")
