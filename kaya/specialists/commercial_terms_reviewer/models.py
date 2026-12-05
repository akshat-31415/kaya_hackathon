"""Input and Result for #18 commercial_terms_reviewer."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """A quote or terms document to review."""

    terms_doc: DocumentRef = Field(description="Commercial terms or quote document")


class Clause(BaseModel):
    """A reviewed clause."""

    topic: Literal[
        "payment", "warranty", "liquidated_damages", "liability_cap", "escalation",
        "validity", "delivery", "title_risk", "termination", "indemnity",
    ] = Field(description="Clause topic")
    quoted_text: str = Field(description="Verbatim clause text")
    risk: Literal["low", "medium", "high"] = Field(description="Risk against the terms checklist")
    deviation: str | None = Field(default=None, description="How it deviates from the checklist")
    recommendation: str | None = Field(default=None, description="Suggested action")
    evidence_id: str | None = Field(default=None, description="Envelope evidence id")


class Result(BaseModel):
    """Reviewed clauses."""

    clauses: list[Clause] = Field(default_factory=list, description="One entry per clause found")
