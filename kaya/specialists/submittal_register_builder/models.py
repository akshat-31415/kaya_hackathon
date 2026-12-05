"""Input and Result for #2 submittal_register_builder."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)
SDType = Literal["SD-01", "SD-02", "SD-03", "SD-04", "SD-05", "SD-06", "SD-07", "SD-08", "SD-09", "SD-10", "SD-11"]


class Input(BaseModel):
    """Specification sections to build a submittal register from."""

    spec_docs: list[DocumentRef] = Field(description="Specification sections")


class SubmittalItem(BaseModel):
    """One required submittal."""

    item_id: str = Field(description="Register item id")
    spec_section: str = Field(description="Specification section number")
    paragraph_ref: str | None = Field(default=None, description="Paragraph reference in the SUBMITTALS article")
    description: str = Field(description="Normalised submittal description")
    sd_type: SDType = Field(description="SD classification code")
    government_approval: bool = Field(description="True when the submittal carries a 'G' designation")
    evidence_id: str | None = Field(default=None, description="Envelope evidence id of the quote")


class Result(BaseModel):
    """The submittal register."""

    submittals: list[SubmittalItem] = Field(default_factory=list, description="Required submittals")
