"""Deterministic leveling: plug missing scope with the median of the other bidders, total and rank (no LLM).

Rules:
- Statuses that need a plug: excluded, not_mentioned and alternate (the base scope item is not in the bid price).
  `included` and `qualified` items carry the bidder's own price and are not plugged.
- Plug amount = median of the prices the other bidders gave for the item with status included or qualified. With no
  such price the item cannot be plugged: it is listed in `unresolved` (the caller reports it) and no amount is added.
- Base total = sum of the bidder's line amounts as recomputed from the bid (never the stated total).
- Leveled total = base total + plugs. Ranking is by leveled total (lowest first); bidders with no leveled total or a
  blocking problem (for example an unreadable price page) are not ranked.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median

PLUG_STATUSES = {"excluded", "not_mentioned", "alternate"}
PRICED_STATUSES = {"included", "qualified"}


@dataclass
class CellIn:
    """One bidder's treatment of one scope item, price computed from the mapped lines."""

    bidder: str
    item_key: str
    status: str
    price: float | None = None


@dataclass
class Plug:
    """A price adjustment."""

    bidder: str
    item_key: str
    amount: float
    basis: str


@dataclass
class LevelOut:
    """Result of leveling."""

    adjustments: list[Plug] = field(default_factory=list)
    leveled_totals: dict[str, float | None] = field(default_factory=dict)
    unresolved: list[tuple[str, str]] = field(default_factory=list)
    ranking: list[str] = field(default_factory=list)


def level(scope_keys: list[str], bidders: list[str], cells: list[CellIn], base_totals: dict[str, float | None],
          blocked: set[str] | None = None) -> LevelOut:
    """Level the bids and rank them. `cells` may omit a (bidder, item): it counts as not_mentioned."""
    blocked = blocked or set()
    by = {(c.bidder, c.item_key): c for c in cells}
    out = LevelOut()
    plugs_by: dict[str, float] = {b: 0.0 for b in bidders}
    for key in scope_keys:
        for b in bidders:
            c = by.get((b, key)) or CellIn(b, key, "not_mentioned")
            if c.status not in PLUG_STATUSES:
                continue
            others = [(o, by[(o, key)].price) for o in bidders
                      if o != b and (o, key) in by and by[(o, key)].status in PRICED_STATUSES
                      and by[(o, key)].price is not None]
            if not others:
                out.unresolved.append((b, key))
                continue
            amount = round(float(median(p for _, p in others)), 2)
            plugs_by[b] += amount
            out.adjustments.append(Plug(b, key, amount, f"median of {len(others)} other bidder price(s) for this "
                                        f"item ({', '.join(f'{p:,.2f}' for _, p in others)}); item is {c.status}"))
    for b in bidders:
        base = base_totals.get(b)
        out.leveled_totals[b] = None if base is None else round(base + plugs_by[b], 2)
    ranked = [b for b in bidders if out.leveled_totals[b] is not None and b not in blocked]
    out.ranking = sorted(ranked, key=lambda b: (out.leveled_totals[b], base_totals.get(b) or 0.0, b))
    return out
