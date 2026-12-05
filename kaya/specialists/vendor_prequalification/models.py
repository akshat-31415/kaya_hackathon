"""Input and Result for #7 vendor_prequalification."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)
Check = Literal["sanctions", "debarment", "safety", "license", "financial", "adverse_news"]


class Input(BaseModel):
    """The vendor to pre-qualify."""

    vendor: Vendor = Field(description="The vendor")
    checks: list[Check] = Field(
        default_factory=lambda: ["sanctions", "debarment", "safety", "license", "financial", "adverse_news"],
        description="Checks to run; all by default",
    )


class ScorecardRow(BaseModel):
    """Outcome of one check."""

    check: Check = Field(description="Which check")
    outcome: Literal["pass", "flag", "fail", "not_run"] = Field(description="Outcome; not_run never counts as pass")
    detail: str = Field(description="What was found or why the check did not run")
    evidence_ids: list[str] = Field(default_factory=list, description="Evidence ids")


class Result(BaseModel):
    """Pre-qualification scorecard."""

    scorecard: list[ScorecardRow] = Field(default_factory=list, description="One row per check")
    overall: Literal["pass", "flag", "fail"] = Field(description="Overall outcome")
    reasons: list[str] = Field(default_factory=list, description="Reasons for the overall outcome")
