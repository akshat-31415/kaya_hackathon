"""Envelope and evidence contract (plan.md section 7.1)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Locator(BaseModel):
    """Where in a source a quote was found."""

    page: int | None = Field(default=None, description="1-based PDF page")
    sheet: str | None = Field(default=None, description="XLSX sheet name")
    row: int | None = Field(default=None, description="1-based data row (header excluded) for CSV/XLSX")
    section: str | None = Field(default=None, description="Spec paragraph reference, e.g. '2.1.3'")
    url: str | None = Field(default=None, description="URL of a web source")
    char_start: int | None = Field(default=None, description="Start character offset in the source text")
    char_end: int | None = Field(default=None, description="End character offset in the source text")


class Evidence(BaseModel):
    """A verbatim quote from a source, with a locator."""

    id: str = Field(description="'E1', unique within the envelope")
    source_id: str = Field(description="Ingestion id: 'doc_<sha1[:12]>' or 'url_<sha1[:12]>'")
    source_title: str = Field(description="Human-readable source title")
    locator: Locator = Field(description="Where the quote sits in the source")
    quote: str = Field(description="Verbatim text from the source, at most 500 characters")
    verified: bool = Field(default=False, description="Set ONLY by the grounding validator, never by the model")


class Finding(BaseModel):
    """One claim backed by evidence."""

    id: str = Field(description="'F1', unique within the envelope")
    claim: str = Field(description="One sentence")
    label: str | None = Field(default=None, description="Specialist-specific enum value as a string")
    confidence: float = Field(description="0 to 1")
    evidence_ids: list[str] = Field(description="Ids of supporting Evidence entries")
    entities: list[str] = Field(
        default_factory=list,
        description="Vendor names, product names and model numbers named in the claim",
    )


class Handoff(BaseModel):
    """Whether a person must look at the result."""

    needed: bool = Field(description="True when a person must act")
    reason: str | None = Field(default=None, description="Why a person is needed")
    question_for_human: str | None = Field(default=None, description="The specific question to ask")


class Usage(BaseModel):
    """Cost and latency of one run."""

    profile: Literal["cloud", "private"]
    provider: str = Field(description="'gemini', 'ollama', 'groq', ...")
    model: str = Field(description="The model that actually answered (after any failover)")
    effort: str = Field(description="reasoning_effort sent, or 'none'")
    llm_calls: int
    input_tokens: int
    output_tokens: int
    web_searches: int
    pages_fetched: int
    est_cost_usd: float = Field(description="At the provider's paid list price; the free tier bills $0")
    latency_s: float
    cache_hit: bool = Field(default=False, description="True when served from the LLM cache")


class Envelope(BaseModel):
    """The wrapper every specialist returns."""

    schema_version: Literal["1.0"] = "1.0"
    specialist: str
    specialist_version: str
    run_id: str
    status: Literal["ok", "needs_review", "not_found", "failed"]
    confidence: float
    result: dict | None = Field(description="Validated against the specialist's Result model before wrapping")
    findings: list[Finding]
    evidence: list[Evidence]
    handoff: Handoff
    warnings: list[str] = Field(default_factory=list)
    usage: Usage
    created_at: str = Field(description="ISO-8601 UTC")
