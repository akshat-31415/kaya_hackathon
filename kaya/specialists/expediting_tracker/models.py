"""Input and Result for #25 expediting_tracker."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class Message(BaseModel):
    """An email from a supplier or buyer."""

    message_id: str = Field(description="Unique message id; processing is idempotent by this id")
    received_at: str = Field(description="Received time (ISO-8601)")
    from_addr: str = Field(description="Sender address")
    subject: str = Field(description="Subject line")
    body: str = Field(description="Body text")


class Input(BaseModel):
    """POs and new messages to process against a persistent state."""

    state_id: str = Field(description="Id of the persistent event log")
    pos: list[PurchaseOrder] = Field(default_factory=list, description="Purchase orders being expedited")
    messages: list[Message] = Field(default_factory=list, description="New messages")


class Update(BaseModel):
    """A change to a PO line read from a message."""

    po_number: str = Field(description="PO number")
    line: str = Field(description="PO line")
    field: Literal["promised_date", "qty", "status"] = Field(description="Field that changed")
    old: str | None = Field(default=None, description="Previous value")
    new: str | None = Field(default=None, description="New value")
    message_id: str = Field(description="Message the change came from")
    evidence_id: str | None = Field(default=None, description="Envelope evidence id")


class Slip(BaseModel):
    """A delivery date that slipped."""

    po_number: str = Field(description="PO number")
    line: str = Field(description="PO line")
    slip_days: int = Field(description="Days the promised date moved")
    vs_need_date_days: int | None = Field(default=None, description="Days promised date is after need date")
    message_id: str | None = Field(default=None, description="Message in which the slip was announced")


class ChaseEmail(BaseModel):
    """A drafted chase email."""

    to: str = Field(description="Recipient address")
    subject: str = Field(description="Subject")
    body: str = Field(description="Body text")


class Result(BaseModel):
    """Updates found and actions drafted."""

    updates: list[Update] = Field(default_factory=list, description="Changes read from the messages")
    slips: list[Slip] = Field(default_factory=list, description="Slipped dates")
    chase_emails: list[ChaseEmail] = Field(default_factory=list, description="Drafted chase emails")
    state_version: int = Field(default=0, description="Number of events in the log after this run")
