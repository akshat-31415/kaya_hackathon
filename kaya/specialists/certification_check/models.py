"""Input and Result for #10 certification_check."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """A product and the certifications claimed for it."""

    product: ItemRef = Field(description="The product")
    claimed: list[str] = Field(description="Claimed certifications or listings")
    docs: list[DocumentRef] = Field(description="Documents to check the claims against")


class CertStatus(BaseModel):
    """Status of one claimed certification."""

    cert: str = Field(description="Certification name")
    status: Literal["confirmed", "not_found", "contradicted"] = Field(description="Check outcome")
    evidence_id: str | None = Field(default=None, description="Envelope evidence id")


class Result(BaseModel):
    """Certification check result."""

    certs: list[CertStatus] = Field(default_factory=list, description="One row per claimed certification")
