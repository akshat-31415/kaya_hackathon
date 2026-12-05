"""Input and Result for #24 schedule_delivery_risk."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)
from kaya.specialists.expediting_tracker.models import Result as ExpeditingResult


class Input(BaseModel):
    """Schedule, POs and updates to assess delivery risk."""

    schedule: DocumentRef = Field(description="CSV with activity_id,name,duration_days,predecessors,item_key")
    project_start: str = Field(description="Project start date (ISO)")
    milestones: list[str] = Field(description="Milestone activity ids")
    pos: list[PurchaseOrder] = Field(default_factory=list, description="Purchase orders")
    updates: list[ExpeditingResult] | None = Field(default=None, description="Results of expediting_tracker (#25)")
    lead_times: list[LeadTimeEstimate] | None = Field(default=None, description="Known lead-time estimates")


class AtRiskItem(BaseModel):
    """An item whose delivery threatens the schedule."""

    item_key: str = Field(description="Item key")
    activity_id: str = Field(description="Schedule activity that needs the item")
    need_date: str | None = Field(default=None, description="Date the activity needs the item (ISO)")
    expected_date: str | None = Field(default=None, description="Expected delivery date (ISO)")
    delay_days: float = Field(default=0, description="Days late versus need date")
    total_float_days: float | None = Field(default=None, description="Total float of the activity")
    critical: bool = Field(default=False, description="True when on the critical path")
    milestone_impact_days: float = Field(default=0, description="Days of milestone delay caused")
    rank: int = Field(description="1 = most urgent")
    actions: list[str] = Field(default_factory=list, description="Suggested actions")
    evidence_ids: list[str] = Field(default_factory=list, description="Evidence ids")


class MilestoneImpact(BaseModel):
    """Delay of one milestone."""

    activity_id: str = Field(description="Milestone activity id")
    impact_days: float = Field(description="Days of delay")


class Result(BaseModel):
    """Delivery risk ranking."""

    at_risk: list[AtRiskItem] = Field(default_factory=list, description="At-risk items, ranked")
    milestone_impacts: list[MilestoneImpact] = Field(default_factory=list, description="Impact per milestone")
