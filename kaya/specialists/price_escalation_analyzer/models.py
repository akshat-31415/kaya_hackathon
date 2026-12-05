"""Input and Result for #29 price_escalation_analyzer."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kaya.schemas import (  # noqa: F401
    Bid, BidLine, DocumentRef, IndexPoint, ItemRef, LeadTimeEstimate, POLine, PurchaseOrder,
    ScheduleActivity, SpecRequirement, Vendor,
)

class POLineTerms(BaseModel):
    """Original price information."""

    original_price: float = Field(description="Original price")
    currency: str = Field(default="USD", description="ISO currency code")
    base_date: str = Field(description="Price base date (ISO)")


class Claim(BaseModel):
    """The supplier's escalation claim."""

    requested_pct: float | None = Field(default=None, description="Requested increase in percent")
    requested_amount: float | None = Field(default=None, description="Requested increase in currency")
    claim_date: str = Field(description="Date of the claim (ISO)")
    cited_index: str | None = Field(default=None, description="Index the supplier cites")


class Input(BaseModel):
    """Claim, price and clause to assess."""

    po_line: POLineTerms = Field(description="Original price terms")
    claim: Claim = Field(description="The claim")
    clause_doc: DocumentRef = Field(description="Document holding the escalation clause")


class ClauseTerms(BaseModel):
    """Terms of the escalation clause."""

    series_id: str | None = Field(default=None, description="Series id from bls_series.json")
    base_period: str | None = Field(default=None, description="Index base period, e.g. '2024-03'")
    adjustment_period: str | None = Field(default=None, description="Index adjustment period")
    adjustable_share_pct: float | None = Field(default=None, description="Share of price that is adjustable, percent")
    cap_pct: float | None = Field(default=None, description="Cap on adjustment, percent")
    floor_pct: float | None = Field(default=None, description="Floor on adjustment, percent")
    threshold_pct: float | None = Field(default=None, description="Index move below which no adjustment applies, percent")
    evidence_id: str | None = Field(default=None, description="Evidence id of the clause quote")


class IndexValue(IndexPoint):
    """An index value with its citation."""

    evidence_id: str | None = Field(default=None, description="Envelope evidence id")


class Result(BaseModel):
    """Escalation assessment, with arithmetic done in Python."""

    clause_terms: ClauseTerms = Field(default_factory=ClauseTerms, description="Terms read from the clause")
    index_values: list[IndexValue] = Field(default_factory=list, description="Index values used")
    justified_pct: float | None = Field(default=None, description="Justified increase, percent")
    justified_amount: float | None = Field(default=None, description="Justified increase in currency")
    requested_amount: float | None = Field(default=None, description="Requested increase in currency")
    difference: float | None = Field(default=None, description="Requested minus justified amount")
    verdict: Literal["justified", "partially_justified", "not_justified", "cannot_determine"] = Field(
        description="Overall verdict"
    )
