"""Input and Result for #26 item_record_linker."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class ItemRecord(BaseModel):
    """A record about an item in one system."""

    system: Literal["spec", "bid", "po", "submittal", "delivery", "invoice"] = Field(description="Source system")
    record_id: str = Field(description="Id unique across all records")
    text: str = Field(description="Free text of the record")
    attributes: ItemRef = Field(description="Attributes parsed from the record")


class Input(BaseModel):
    """Records to link."""

    records: list[ItemRecord] = Field(description="Records from several systems")


class Cluster(BaseModel):
    """Records that describe the same item."""

    item_key: str = Field(description="Item key shared by the members")
    member_ids: list[str] = Field(description="Record ids in the cluster")
    confidence: float = Field(description="0 to 1")
    basis: str = Field(description="Why the records were merged")


class Ambiguous(BaseModel):
    """Records that might be the same item but could not be decided."""

    record_ids: list[str] = Field(description="Record ids involved")
    reason: str = Field(description="Why it is ambiguous")


class Result(BaseModel):
    """Linking result."""

    clusters: list[Cluster] = Field(default_factory=list, description="Merged records")
    unmatched: list[str] = Field(default_factory=list, description="Record ids matching nothing")
    ambiguous: list[Ambiguous] = Field(default_factory=list, description="Undecided groups")
