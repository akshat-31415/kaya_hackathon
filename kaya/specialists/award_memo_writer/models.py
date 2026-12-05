"""Input and Result for #19 award_memo_writer."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)
from kaya.specialists.bid_leveling.models import Result as BidLevelingResult
from kaya.specialists.vendor_prequalification.models import Result as PrequalResult


class Input(BaseModel):
    """Upstream results to write the memo from."""

    bid_leveling: BidLevelingResult = Field(description="Result of bid_leveling (#15)")
    prequal: list[PrequalResult] | None = Field(default=None, description="Results of vendor_prequalification (#7)")


class MemoReason(BaseModel):
    """One reason in the memo."""

    text: str = Field(description="Reason; every number must appear in the inputs")
    source_finding_ids: list[str] = Field(default_factory=list, description="Finding ids that support it")


class Result(BaseModel):
    """The award memo."""

    recommended_bidder: str | None = Field(default=None, description="Recommended bidder")
    memo_markdown: str = Field(description="Memo in Markdown")
    reasons: list[MemoReason] = Field(default_factory=list, description="Reasons with sources")
