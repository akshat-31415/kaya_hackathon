"""Deterministic core of #23: line matching (reusing #26's scoring) and field-by-field comparison.

Lines are matched one-to-one: first by #26's scorer (model number, tag, similarity, ratings; records with a rating
conflict never match), then leftover pairs that differ only in model number are matched by description so the model
difference can be reported. Fields are compared in Python with tolerances; `extended` is reported whenever the two extensions
differ (a printed one, else quantity times unit price), also when a quantity or price change causes it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from rapidfuzz import fuzz

from kaya.schemas import ItemRef
from kaya.specialists.item_record_linker import core as linker
from kaya.specialists.item_record_linker.models import ItemRecord

PRICE_TOL = 0.005
EXT_TOL = 0.01
_INCOTERMS = re.compile(r"\b(EXW|FCA|FAS|FOB|CFR|CIF|CPT|CIP|DAP|DPU|DDP|DAT|DDU)\b", re.IGNORECASE)
_TERM_FILLER = {"payment", "terms", "term", "days", "day", "due", "within", "from", "invoice", "date", "of", "the",
                "after", "receipt", "upon"}


@dataclass
class LineRec:
    """A verified line of one document."""

    idx: int
    label: str | None
    description: str
    model: str | None
    qty: float | None
    unit_price: float | None
    extended: float | None
    delivery: str | None
    quote: str
    locator: dict
    maker: str | None = None

    def key(self) -> str:
        """Short identifier used as a line key in the output."""
        return (self.label or self.model or self.description or f"#{self.idx}").strip()


def _rec(l: LineRec, system: str) -> linker.Rec:
    text = f"{l.description} {l.maker or ''} {l.model or ''}".strip()
    item = ItemRef(item_key=f"l{l.idx}", description=l.description, manufacturer=l.maker, model=l.model)
    return linker.prepare(ItemRecord(system=system, record_id=f"{system}{l.idx}", text=text, attributes=item))


def match_lines(quote: list[LineRec], po: list[LineRec]) -> tuple[list[tuple[LineRec, LineRec]], list[LineRec],
                                                                  list[LineRec]]:
    """One-to-one matches (quote line, PO line), then the unmatched quote lines and unmatched PO lines."""
    qr = [_rec(l, "bid") for l in quote]
    pr = [_rec(l, "po") for l in po]
    cands = []
    for i, a in enumerate(qr):
        for j, b in enumerate(pr):
            p = linker.score_pair(a, b)
            if p is None:
                continue
            bonus = 0.1 if quote[i].label and quote[i].label == po[j].label else 0.0
            s = p.score + bonus
            if s >= linker.AMBIGUOUS_MIN:
                cands.append((s, i, j))
    used_q, used_p, pairs = set(), set(), []
    for s, i, j in sorted(cands, key=lambda c: -c[0]):
        if i in used_q or j in used_p:
            continue
        used_q.add(i)
        used_p.add(j)
        pairs.append((i, j))
    # second pass: leftovers that conflict only on model number
    left = []
    for i, a in enumerate(qr):
        for j, b in enumerate(pr):
            if i in used_q or j in used_p or linker.rating_relation(a, b) == "conflict":
                continue
            sim = fuzz.token_sort_ratio(linker.norm_text(quote[i].description), linker.norm_text(po[j].description)) / 100
            same_label = bool(quote[i].label and quote[i].label == po[j].label)
            if sim >= 0.6 or (same_label and sim >= 0.4):
                left.append((sim + (0.2 if same_label else 0.0), i, j))
    for s, i, j in sorted(left, key=lambda c: -c[0]):
        if i in used_q or j in used_p:
            continue
        used_q.add(i)
        used_p.add(j)
        pairs.append((i, j))
    pairs.sort()
    return ([(quote[i], po[j]) for i, j in pairs], [l for i, l in enumerate(quote) if i not in used_q],
            [l for j, l in enumerate(po) if j not in used_p])


def fmt_num(v: float | None) -> str | None:
    """A number for display (no trailing zeros for quantities, two decimals when fractional)."""
    if v is None:
        return None
    return f"{v:.2f}" if abs(v - round(v)) > 1e-9 else f"{v:g}"


def canon_payment(t: str | None) -> str:
    """Payment terms reduced to their significant tokens ('Net 30 days' and 'net 30' agree)."""
    toks = re.findall(r"[a-z0-9]+", (t or "").lower())
    return " ".join(x for x in toks if x not in _TERM_FILLER)


def same_payment(a: str | None, b: str | None) -> bool:
    """True when two payment-terms texts mean the same."""
    return canon_payment(a) == canon_payment(b)


def same_incoterms(a: str | None, b: str | None) -> bool:
    """True when two incoterm texts have the same code and (when both name one) the same place."""
    ma, mb = _INCOTERMS.search(a or ""), _INCOTERMS.search(b or "")
    if ma and mb:
        if ma.group(1).upper() != mb.group(1).upper():
            return False
        pa = re.sub(r"[^a-z0-9 ]", " ", (a or "")[ma.end():].lower()).split()
        pb = re.sub(r"[^a-z0-9 ]", " ", (b or "")[mb.end():].lower()).split()
        pa = [x for x in pa if x not in _TERM_FILLER and x != "incoterms"]
        pb = [x for x in pb if x not in _TERM_FILLER and x != "incoterms"]
        return (not pa or not pb or set(pa) <= set(pb) or set(pb) <= set(pa)
                or fuzz.token_sort_ratio(" ".join(pa), " ".join(pb)) >= 80)
    return re.sub(r"[^a-z0-9]", "", (a or "").lower()) == re.sub(r"[^a-z0-9]", "", (b or "").lower())


def _ext(l: LineRec) -> float | None:
    """The printed extension, else quantity times unit price computed here."""
    if l.extended is not None:
        return l.extended
    if l.qty is not None and l.unit_price is not None:
        return round(l.qty * l.unit_price, 2)
    return None


def compare_model(q: LineRec, p: LineRec) -> bool:
    """True when both lines state a model number and the numbers differ."""
    qm, pm = linker.norm_model(q.model), linker.norm_model(p.model)
    return bool(qm and pm and qm != pm)


def compare_pair(q: LineRec, p: LineRec) -> list[tuple[str, str | None, str | None]]:
    """[(field, quote value, PO value)] for the fields that differ between two matched lines."""
    out = []
    if compare_model(q, p):
        out.append(("model", q.model, p.model))
    if q.qty is not None and p.qty is not None and abs(q.qty - p.qty) > 1e-9:
        out.append(("qty", fmt_num(q.qty), fmt_num(p.qty)))
    price_differs = q.unit_price is not None and p.unit_price is not None and abs(q.unit_price - p.unit_price) > PRICE_TOL
    if price_differs:
        out.append(("unit_price", fmt_num(q.unit_price), fmt_num(p.unit_price)))
    qe, pe = _ext(q), _ext(p)
    if qe is not None and pe is not None and abs(qe - pe) > EXT_TOL:
        out.append(("extended", fmt_num(qe), fmt_num(pe)))
    if q.delivery and p.delivery and q.delivery != p.delivery:
        out.append(("delivery_date", q.delivery, p.delivery))
    return out
