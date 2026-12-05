"""Input and Result for #13 bidder_question_responder."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """A bidder's question and the documents that may answer it."""

    question: str = Field(description="The bidder's question")
    spec_docs: list[DocumentRef] = Field(description="Specification documents")


class Result(BaseModel):
    """Answer drawn from the specification."""

    answer: str | None = Field(default=None, description="Answer quoting the spec, or null if the spec does not answer")
    needs_addendum: bool = Field(default=False, description="True when the spec does not answer the question")
    evidence_ids: list[str] = Field(default_factory=list, description="Evidence ids")
