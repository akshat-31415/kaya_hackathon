"""Deterministic core of #25: the append-only event log, replay, date arithmetic and slip computation.

The log (`<runs dir>/state/<state_id>.jsonl`) holds two kinds of events, one JSON object per line:
  baseline: the first time a PO line is seen (its promised date, need date and quantity);
  message:  one processed message with its stored text and the raw changes read from it.
The state is always recomputed by replaying the events ordered by received time, so processing is idempotent by
message_id and a restart (or a message arriving late) cannot change the outcome. Pure Python; no model calls here.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from kaya.engine import config

_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december"]
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


# ------------------------------------------------------------------ log file

def state_path(state_id: str) -> Path:
    """Log file of a state id (an unsafe id is replaced by a hash of itself)."""
    safe = state_id if re.fullmatch(r"[A-Za-z0-9_.\-]{1,100}", state_id) and not state_id.startswith(".") else \
        "s_" + hashlib.sha1(state_id.encode()).hexdigest()[:16]
    d = config.runs_dir() / "state"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{safe}.jsonl"


def read_events(path: Path) -> list[dict]:
    """All complete events; a truncated last line (a crash while writing) is ignored."""
    if not path.exists():
        return []
    events = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(ev, dict) and ev.get("type") in ("header", "baseline", "message"):
            events.append(ev)
    return events


def append_events(path: Path, events: list[dict]) -> None:
    """Append events, one line each, flushed to disk; a torn previous line is first closed off."""
    if not events:
        return
    needs_newline = False
    if path.exists() and path.stat().st_size > 0:
        with open(path, "rb") as r:
            r.seek(-1, os.SEEK_END)
            needs_newline = r.read(1) != b"\n"
    with open(path, "ab") as f:
        if needs_newline:
            f.write(b"\n")
        for ev in events:
            f.write((json.dumps(ev, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())


# ------------------------------------------------------------------ names and dates

def norm_po(s: str) -> str:
    """PO number reduced to upper-case letters and digits."""
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def norm_line(s: str | None) -> str:
    """Line label reduced to its number or lower-case text ('Line 02' -> '2')."""
    t = re.sub(r"^(line|item|ln)\s*[#:]?\s*", "", (s or "").strip().lower())
    t = re.sub(r"[^a-z0-9]", "", t)
    return t.lstrip("0") or t


def parse_date(s: str | None) -> date | None:
    """ISO date (or date-time) to a date; None when it is not one."""
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).strip().replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(str(s).strip()[:10])
        except ValueError:
            return None


def received_key(received_at: str) -> tuple:
    """Sort key for a received timestamp (unparseable values sort last, by text)."""
    try:
        d = datetime.fromisoformat(received_at.strip().replace("Z", "+00:00"))
        return (0, d.replace(tzinfo=None).isoformat())
    except ValueError:
        return (1, received_at)


def add_business_days(d: date, n: int) -> date:
    """d plus n weekdays (n may be negative)."""
    step = 1 if n >= 0 else -1
    left = abs(n)
    while left:
        d += timedelta(days=step)
        if d.weekday() < 5:
            left -= 1
    return d


def shifted(d: date, amount: float, unit: str) -> date:
    """d moved by amount days, weeks or business days."""
    if unit == "weeks":
        return d + timedelta(days=round(amount * 7))
    if unit == "business_days":
        return add_business_days(d, round(amount))
    return d + timedelta(days=round(amount))


def date_in_quote(iso: str, quote: str) -> bool:
    """True when the quote states the date (ISO, 'March 14', '14 Mar 2027', '3/14') or a weekday that matches it."""
    d = parse_date(iso)
    if d is None:
        return False
    q = quote.lower()
    if d.isoformat() in q:
        return True
    day, mon = d.day, d.month
    name = _MONTHS[mon - 1]
    month_pat = rf"(?:{name}|{name[:3]}\.?)"
    day_pat = rf"0?{day}(?:st|nd|rd|th)?"
    if re.search(rf"\b{month_pat}\s+{day_pat}\b", q) or re.search(rf"\b{day_pat}\s+(?:of\s+)?{month_pat}\b", q):
        return True
    if re.search(rf"\b0?{mon}[/.\-]0?{day}\b", q) or re.search(rf"\b0?{day}[/.\-]0?{mon}\b", q):
        return True
    wd = _WEEKDAYS[d.weekday()]
    return bool(re.search(rf"\b{wd}\b", q)) and not re.search(r"\b(?:january|february|march|april|june|july|"
                                                              r"august|september|october|november|december)\b", q)


# ------------------------------------------------------------------ state replay

@dataclass
class LineState:
    """Current state of one PO line."""

    po_number: str
    line: str
    description: str
    qty: float
    promised: date | None
    need: date | None
    baseline_promised: date | None
    baseline_qty: float
    status: str | None = None
    vendor: str = ""
    contact: str | None = None


@dataclass
class Replay:
    """The outcome of replaying a log."""

    lines: dict[tuple[str, str], LineState] = field(default_factory=dict)
    updates: list[dict] = field(default_factory=list)
    slips: list[dict] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)


def baseline_event(po, line) -> dict:  # noqa: ANN001 (PurchaseOrder, POLine)
    """The baseline event for a PO line."""
    return {"type": "baseline", "po_number": po.po_number, "line": line.line, "vendor": po.vendor.name,
            "description": line.description, "qty": line.qty, "promised_date": line.promised_date,
            "need_date": line.need_date}


def _po_candidates(lines: dict, po_number: str) -> list[LineState]:
    """Lines of the PO named by a string: an exact match of the number, else a known PO number contained in it."""
    pn = norm_po(po_number)
    exact = [s for (p, _), s in lines.items() if norm_po(p) == pn]
    if exact or not pn:
        return exact
    known = sorted({norm_po(p) for (p, _) in lines if norm_po(p)}, key=len, reverse=True)
    hit = next((k for k in known if k in pn), None)
    return [s for (p, _), s in lines.items() if hit and norm_po(p) == hit]


def _resolve(lines: dict, po_number: str, line: str | None) -> list[LineState]:
    cands = _po_candidates(lines, po_number)
    if line is None or not str(line).strip():
        return cands
    ln = norm_line(line)
    exact = [s for s in cands if norm_line(s.line) == ln]
    return exact if exact else cands  # an unreadable line label falls back to the whole PO (narrowed by the text)


def strip_quoted(text: str) -> str:
    """The text without quoted lines (starting with '>') and everything after a forwarded-message marker."""
    out = []
    for ln in text.splitlines():
        if re.match(r"\s*-+\s*(forwarded|original) message", ln, re.IGNORECASE):
            break
        if not ln.lstrip().startswith(">"):
            out.append(ln)
    return "\n".join(out)


def mentioned_lines(cands: list[LineState], text: str) -> list[LineState]:
    """The candidate lines a text names explicitly ("line 2", "item 2" or the line's description)."""
    low = re.sub(r"\s+", " ", text.lower())
    out = []
    for st in cands:
        n = norm_line(st.line)
        desc = re.sub(r"\s+", " ", st.description.lower()).strip()
        if re.search(rf"\b(?:line|item|ln)s?\s*(?:no\.?|#|number)?\s*0*{re.escape(n)}\b", low) or \
                (len(desc) >= 6 and desc in low):
            out.append(st)
    return out


def fingerprint(profile: str, model: str, pos) -> dict:  # noqa: ANN001
    """What a log was built from: the profile, the model and a hash of each PO line's baseline fields."""
    lines = {f"{po.po_number}|{ln.line}": hashlib.sha1(json.dumps(
        [ln.description, ln.qty, ln.promised_date, ln.need_date], sort_keys=True).encode()).hexdigest()[:12]
        for po in pos for ln in po.lines}
    return {"type": "header", "profile": profile, "model": model, "lines": lines}


def log_is_stale(header: dict | None, fp: dict) -> bool:
    """True when the log was made under another profile or model, or a known PO line has since changed."""
    if header is None:
        return True
    if header.get("profile") != fp["profile"] or header.get("model") != fp["model"]:
        return True
    old = header.get("lines", {})
    return any(old[k] != v for k, v in fp["lines"].items() if k in old)


def replay(events: list[dict]) -> Replay:
    """Recompute the state and the update/slip lists from the events."""
    rp = Replay()
    events = [e for e in events if e["type"] != "header"]
    for ev in events:
        if ev["type"] == "baseline":
            key = (ev["po_number"], str(ev["line"]))
            if key not in rp.lines:
                p = parse_date(ev.get("promised_date"))
                rp.lines[key] = LineState(ev["po_number"], str(ev["line"]), ev.get("description", ""),
                                          float(ev.get("qty") or 0), p, parse_date(ev.get("need_date")), p,
                                          float(ev.get("qty") or 0), vendor=ev.get("vendor", ""))
    msgs = [e for e in events if e["type"] == "message"]
    seen: set[str] = set()
    ordered = sorted(enumerate(msgs), key=lambda t: (received_key(t[1].get("received_at", "")), t[0]))
    for _, m in ordered:
        if m["message_id"] in seen:
            continue
        seen.add(m["message_id"])
        for ch in m.get("changes", []):
            targets = _resolve(rp.lines, ch.get("po_number", ""), ch.get("line"))
            if targets:
                po_lines = _resolve(rp.lines, ch.get("po_number", ""), None)
                text = f"{m.get('subject', '')} {strip_quoted(m.get('body', ''))}"
                named = mentioned_lines(po_lines, ch.get("quote", "")) or mentioned_lines(po_lines, text)
                label_ok = not str(ch.get("line") or "").strip() or any(
                    norm_line(x.line) == norm_line(ch["line"]) for x in po_lines)
                if named:  # the message names lines: a change may only touch those
                    kept = [t for t in targets if t in named]
                    targets = kept if kept else (named if not label_ok or ch.get("line") is None else [])
                elif not label_ok and len(po_lines) > 1:  # an unreadable label and no line named: do not guess
                    targets = []
            if not targets:
                rp.dropped.append(f"{m['message_id']}: no PO line matches {ch.get('po_number')} {ch.get('line')}")
                continue
            for st in targets:
                _apply(rp, st, ch, m)
    return rp


def _apply(rp: Replay, st: LineState, ch: dict, m: dict) -> None:
    fld = ch.get("field")
    base = {"po_number": st.po_number, "line": st.line, "field": fld, "message_id": m["message_id"],
            "quote": ch.get("quote", ""), "relative": bool(ch.get("delay_amount") is not None
                                                           and not ch.get("new_date"))}
    if fld == "promised_date":
        new = parse_date(ch.get("new_date"))
        if new is None and ch.get("delay_amount") is not None and st.promised is not None:
            new = shifted(st.promised, float(ch["delay_amount"]), ch.get("delay_unit") or "days")
        if new is None:
            rp.dropped.append(f"{m['message_id']}: cannot compute a new date for {st.po_number} line {st.line}")
            return
        if new == st.promised:
            return
        old = st.promised
        st.promised = new
        st.contact = m.get("from_addr") or st.contact
        rp.updates.append({**base, "old": old.isoformat() if old else None, "new": new.isoformat()})
        if old is not None and new > old:
            rp.slips.append({"po_number": st.po_number, "line": st.line, "slip_days": (new - old).days,
                             "vs_need_date_days": (new - st.need).days if st.need else None,
                             "message_id": m["message_id"]})
    elif fld == "qty" and ch.get("new_qty") is not None:
        new_q = float(ch["new_qty"])
        if new_q != st.qty:
            rp.updates.append({**base, "old": f"{st.qty:g}", "new": f"{new_q:g}"})
            st.qty = new_q
    elif fld == "status" and ch.get("new_status"):
        new_s = str(ch["new_status"]).strip()
        if new_s and new_s != st.status:
            rp.updates.append({**base, "old": st.status, "new": new_s})
            st.status = new_s


def chase_email(st: LineState) -> dict | None:
    """A chase email for a line whose promised date is after its need date (None otherwise or without a contact)."""
    if not st.promised or not st.need or st.promised <= st.need or not st.contact:
        return None
    late = (st.promised - st.need).days
    body = (f"Hello,\n\nOur records show PO {st.po_number}, line {st.line} ({st.description}) promised for "
            f"{st.promised.isoformat()}. The site needs it by {st.need.isoformat()}, which is {late} day"
            f"{'s' if late != 1 else ''} earlier. Please confirm whether the delivery can be brought forward to "
            f"{st.need.isoformat()} or earlier, or send the earliest date you can commit to and what is holding it up."
            f"\n\nThank you.")
    return {"to": st.contact, "subject": f"PO {st.po_number} line {st.line}: delivery date needs to be recovered",
            "body": body}
