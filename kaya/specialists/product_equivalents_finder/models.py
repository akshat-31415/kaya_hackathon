"""Input and Result for #9 product_equivalents_finder."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class SpecifiedProduct(BaseModel):
    """The product named in the specification."""

    manufacturer: str | None = Field(default=None, description="Specified manufacturer")
    model: str | None = Field(default=None, description="Specified model")
    category: str = Field(description="Product category")


class Input(BaseModel):
    """What to find equivalents for."""

    specified: SpecifiedProduct = Field(description="The specified product")
    requirements: list[SpecRequirement] = Field(description="Requirements an equivalent must meet")
    candidates: list[DocumentRef] | None = Field(default=None, description="Local data sheets to consider first")
    k: int = Field(default=5, description="Maximum number of alternatives")
    use_web: bool = Field(default=True, description="Search the web for more data sheets")


class RequirementCheck(BaseModel):
    """How one alternative fares on one requirement."""

    req_id: str = Field(description="Requirement id")
    status: Literal["meets", "falls_short", "unknown"] = Field(description="Comparison outcome")
    value_found: str | None = Field(default=None, description="Value found in the source")
    evidence_id: str | None = Field(default=None, description="Envelope evidence id")


class Alternative(BaseModel):
    """A candidate equivalent product."""

    manufacturer: str = Field(description="Manufacturer as in the source")
    model: str = Field(description="Model number as in the source")
    source: DocumentRef = Field(description="Local document or URL the model number came from")
    per_requirement: list[RequirementCheck] = Field(default_factory=list, description="Per-requirement comparison")
    overall: Literal["equivalent", "partial", "not_equivalent"] = Field(description="Overall judgement")


class Result(BaseModel):
    """Equivalent products found."""

    alternatives: list[Alternative] = Field(default_factory=list, description="Alternatives, best first")
