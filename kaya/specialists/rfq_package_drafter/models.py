"""Input and Result for #12 rfq_package_drafter.

Ambiguity note: the card says "every line -> req_ids" for text lists. `requirement_map` links each non-bid-form line
(by `target`, e.g. "inclusions[2]") to requirement ids; bid form lines carry `req_ids` directly.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """What the RFQ must cover."""

    package_name: str = Field(description="Procurement package name")
    requirements: list[SpecRequirement] = Field(description="Requirements to carry into the RFQ")
    scope_items: list[ItemRef] = Field(description="Items in the package")
    due_date: str = Field(description="Bid due date (ISO)")
    questions_deadline: str = Field(description="Deadline for bidder questions (ISO)")


class BidFormLine(BaseModel):
    """One line of the bid form."""

    line: str = Field(description="Line number")
    description: str = Field(description="Line description")
    unit: str | None = Field(default=None, description="Unit of measure")
    qty: float | None = Field(default=None, description="Quantity")
    req_ids: list[str] = Field(default_factory=list, description="Requirement ids this line answers")


class RequirementLink(BaseModel):
    """Links a text line of the RFQ to requirements."""

    target: str = Field(description="Which line, e.g. 'inclusions[0]' or 'submittal_requirements[1]'")
    req_ids: list[str] = Field(description="Requirement ids behind the line")


class Result(BaseModel):
    """The drafted RFQ package."""

    scope_of_work: str = Field(description="Scope of work text")
    inclusions: list[str] = Field(default_factory=list, description="What the price must include")
    exclusions_to_price: list[str] = Field(default_factory=list, description="Items bidders must price separately")
    bid_form: list[BidFormLine] = Field(default_factory=list, description="Bid form lines")
    submittal_requirements: list[str] = Field(default_factory=list, description="Submittals required with the bid")
    requirement_map: list[RequirementLink] = Field(default_factory=list, description="Requirement ids per text line")
