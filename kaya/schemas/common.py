"""Shared literals and helpers for the Kaya schemas."""
from __future__ import annotations

import hashlib
import re
from typing import Literal

Comparator = Literal["eq", "min", "max", "range", "text"]
Status = Literal["ok", "needs_review", "not_found", "failed"]
Profile = Literal["cloud", "private"]


def slug(text: str | None) -> str:
    """Lower-case a string and collapse every run of non-alphanumerics into one hyphen."""
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


def make_item_key(category: str | None, rating: str | None, source_text: str | None) -> str:
    """Build the join key `slug(category)-slug(rating)-sha1(source_text)[:6]`."""
    digest = hashlib.sha1((source_text or "").encode("utf-8")).hexdigest()[:6]
    parts = [slug(category), slug(rating), digest]
    return "-".join(p for p in parts if p)
