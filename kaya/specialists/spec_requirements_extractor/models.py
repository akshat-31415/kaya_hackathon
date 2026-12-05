"""Input and Result for #1 spec_requirements_extractor."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)
class Input(BaseModel):
    """Which specification section to extract requirements from."""

    spec_doc: DocumentRef = Field(description="The specification section (UFGS .SEC XML or PDF)")
    focus: str | None = Field(default=None, description="Optional topic to concentrate on, e.g. 'generator ratings'")


class Result(BaseModel):
    """Requirements extracted from one specification section."""

    section_number: str | None = Field(default=None, description="Section number, e.g. '26 32 15'")
    section_title: str | None = Field(default=None, description="Section title")
    requirements: list[SpecRequirement] = Field(default_factory=list, description="Extracted requirements")
