"""Input and Result for #21 submittal_compliance.

Backward-compatible additions by WP-B: ComplianceItem.section_ref, .parameter and .mandatory (optional). They let
scorers match by section_ref + parameter when req_ids differ, and let #22 tell minor deviations from mandatory ones.

Ambiguity note: `wrong_product` is an added Result flag so submittal_review_drafter (#22) can apply its
"wrong product -> rejected" rule.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Input(BaseModel):
    """Requirements (or the spec to extract them from) and the submittal to check."""

    requirements: list[SpecRequirement] | None = Field(default=None, description="Requirements to check against")
    spec_doc: DocumentRef | None = Field(default=None, description="Spec to extract requirements from if none given")
    submittal_docs: list[DocumentRef] = Field(description="Submittal documents, e.g. data sheets")


class ComplianceItem(BaseModel):
    """Compliance of the submittal with one requirement."""

    req_id: str = Field(description="Requirement id")
    status: Literal["complies", "deviates", "missing", "not_applicable"] = Field(description="Outcome")
    spec_value: str | None = Field(default=None, description="Value the spec requires")
    submitted_value: str | None = Field(default=None, description="Value found in the submittal")
    spec_evidence_id: str | None = Field(default=None, description="Evidence id of the spec quote")
    submittal_evidence_id: str | None = Field(default=None, description="Evidence id of the submittal quote")
    note: str | None = Field(default=None, description="Short explanation")
    section_ref: str | None = Field(default=None, description="Spec paragraph of the requirement (added by WP-B)")
    parameter: str | None = Field(default=None, description="Requirement parameter name (added by WP-B)")
    mandatory: bool | None = Field(
        default=None,
        description="Whether the requirement is mandatory (added by WP-B); null is treated as mandatory by "
                    "submittal_review_drafter",
    )


class Counts(BaseModel):
    """Number of items per status."""

    complies: int = Field(default=0, description="Number of items with status complies")
    deviates: int = Field(default=0, description="Number of items with status deviates")
    missing: int = Field(default=0, description="Number of items with status missing")
    not_applicable: int = Field(default=0, description="Number of items with status not_applicable")


class Result(BaseModel):
    """Compliance review result."""

    items: list[ComplianceItem] = Field(default_factory=list, description="One entry per requirement")
    counts: Counts = Field(default_factory=Counts, description="Items per status")
    recommended_action: str | None = Field(default=None, description="Suggested next step")
    wrong_product: bool = Field(default=False, description="True when the submittal is for the wrong product category")
