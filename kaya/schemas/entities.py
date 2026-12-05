"""Shared entities (plan.md section 7.2). Dates are ISO strings; money is a float plus an ISO currency code."""
from __future__ import annotations

from pydantic import BaseModel, Field

from kaya.schemas.common import Comparator


class DocumentRef(BaseModel):
    """Points at a document: a path (relative to the case dir, or absolute), a URL, or an ingested source id."""

    path: str | None = Field(default=None, description="File path, relative to the case directory or absolute")
    url: str | None = Field(default=None, description="Web URL")
    source_id: str | None = Field(default=None, description="Ingestion id 'doc_<sha1[:12]>' or 'url_<sha1[:12]>'")
    title: str | None = Field(default=None, description="Human-readable title")


class SpecRequirement(BaseModel):
    """One requirement taken from a specification paragraph."""

    req_id: str = Field(description="Unique id within the extraction")
    section_ref: str = Field(description="Spec section and paragraph, e.g. '26 32 15 2.1.3'")
    text: str = Field(description="Requirement text")
    category: str = Field(description="Requirement category, e.g. rating, performance, submittal, testing")
    parameter: str | None = Field(default=None, description="Parameter name, e.g. 'output power'")
    value: str | None = Field(default=None, description="Required value as written")
    unit: str | None = Field(default=None, description="Unit of the value")
    comparator: Comparator = Field(default="text", description="eq, min, max, range or text")
    value_max: str | None = Field(default=None, description="Upper bound when comparator is range")
    mandatory: bool = Field(default=True, description="True for 'shall'-type requirements")
    evidence_id: str | None = Field(default=None, description="Envelope evidence id of the quote")


class ItemRef(BaseModel):
    """An item of equipment or material, the unit joined across specialists."""

    item_key: str = Field(description="Join key: slug(category)-slug(rating)-short hash of source text")
    description: str = Field(description="Item description")
    manufacturer: str | None = Field(default=None, description="Manufacturer as stated in the source")
    model: str | None = Field(default=None, description="Model number as stated in the source")
    rating_value: float | None = Field(default=None, description="Rating value, e.g. 2000")
    rating_unit: str | None = Field(default=None, description="Rating unit from the units table, e.g. 'kW'")
    qty: float | None = Field(default=None, description="Quantity")
    tag: str | None = Field(default=None, description="Equipment tag on drawings or schedules")


class Vendor(BaseModel):
    """A vendor, manufacturer or subcontractor."""

    name: str = Field(description="Legal or trade name")
    website: str | None = Field(default=None, description="Website URL")
    country: str | None = Field(default=None, description="Country")
    state: str | None = Field(default=None, description="State or province")
    identifiers: dict[str, str] = Field(default_factory=dict, description="Known ids, e.g. licence or registry numbers")


class Bid(BaseModel):
    """A submitted bid."""

    bidder: str = Field(description="Bidder name")
    doc: DocumentRef = Field(description="The bid document")
    total: float | None = Field(default=None, description="Bid total")
    currency: str = Field(default="USD", description="ISO currency code")


class BidLine(BaseModel):
    """One priced line of a bid."""

    bidder: str = Field(description="Bidder name")
    line_no: str = Field(description="Line number or label as in the bid")
    description: str = Field(description="Line description")
    qty: float | None = Field(default=None, description="Quantity")
    unit: str | None = Field(default=None, description="Unit of measure")
    unit_price: float | None = Field(default=None, description="Unit price")
    extended: float | None = Field(default=None, description="Extended price as stated")
    item_key: str | None = Field(default=None, description="Join key once linked to an item")


class POLine(BaseModel):
    """One line of a purchase order."""

    line: str = Field(description="PO line number")
    item_key: str = Field(description="Join key of the item")
    description: str = Field(description="Line description")
    qty: float = Field(description="Ordered quantity")
    unit_price: float = Field(description="Unit price")
    promised_date: str | None = Field(default=None, description="Vendor's promised delivery date (ISO)")
    need_date: str | None = Field(default=None, description="Need-on-site date (ISO)")


class PurchaseOrder(BaseModel):
    """A purchase order."""

    po_number: str = Field(description="PO number")
    vendor: Vendor = Field(description="The supplier")
    lines: list[POLine] = Field(default_factory=list, description="PO lines")


class ScheduleActivity(BaseModel):
    """One activity of a project schedule."""

    activity_id: str = Field(description="Activity id")
    name: str = Field(description="Activity name")
    duration_days: float = Field(description="Duration in days")
    predecessors: list[str] = Field(default_factory=list, description="Predecessor activity ids")
    item_key: str | None = Field(default=None, description="Item procured by this activity, if any")


class LeadTimeEstimate(BaseModel):
    """A lead-time range for an item, in weeks."""

    item_key: str = Field(description="Join key of the item")
    p10_weeks: float = Field(description="10th percentile, weeks")
    p50_weeks: float = Field(description="Median, weeks")
    p90_weeks: float = Field(description="90th percentile, weeks")
    as_of: str = Field(description="Date the estimate is valid for (ISO)")


class IndexPoint(BaseModel):
    """One value of a price index series."""

    series_id: str = Field(description="Series id from bls_series.json")
    period: str = Field(description="Period, e.g. '2024-03'")
    value: float = Field(description="Index value")
