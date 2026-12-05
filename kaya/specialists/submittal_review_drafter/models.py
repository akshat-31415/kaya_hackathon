"""Input and Result for #22 submittal_review_drafter."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)
from kaya.specialists.submittal_compliance.models import Result as ComplianceResult


class Input(BaseModel):
    """The compliance review to draft a stamp for."""

    compliance: ComplianceResult = Field(description="Result of submittal_compliance (#21)")


class ReviewComment(BaseModel):
    """A review comment on one requirement."""

    req_id: str = Field(description="Requirement id")
    comment: str = Field(description="Comment for the submitting contractor")


class Result(BaseModel):
    """Review stamp and comments."""

    stamp: Literal["approved", "approved_as_noted", "revise_and_resubmit", "rejected"] = Field(
        description="Review stamp, set by a Python rule"
    )
    comments: list[ReviewComment] = Field(default_factory=list, description="One comment per deviates or missing item")
