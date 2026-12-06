"""Expediting tracker (#25).

prepare (Python): record a baseline for every PO line seen for the first time; find the messages not yet in the log.
run (LLM, one call per chunk of new messages): the model reads dated changes with verbatim quotes. Python checks
    every quote and date, appends one event per message to the log (so a crash loses at most one chunk), replays the
    whole log in received order, and computes updates, slips (against need dates) and chase emails itself.
Idempotent: a message_id already in the log is never processed again; the result is always rebuilt from the log.
"""
from __future__ import annotations

import hashlib
import time
from typing import Literal

from pydantic import BaseModel, Field

from kaya.engine import config, ingest
from kaya.engine.context import Final, RunContext
from kaya.engine.grounding import quote_matches
from kaya.specialists.expediting_tracker import core
from kaya.specialists.expediting_tracker.models import ChaseEmail, Input, Result, Slip, Update

CHUNK = 6
CALL_EFFORT = "low"  # extraction is reading, not reasoning; keeps slow reasoning models fast
CALL_MAX_TOKENS = 6000


class RawChange(BaseModel):
    """One change of a PO line read from a message."""

    po_number: str = Field(description="PO number exactly as the message states it")
    line: str | None = Field(default=None, description="PO line; null only when the change clearly covers every line")
    field: Literal["promised_date", "qty", "status"] = Field(description="What changed")
    new_date: str | None = Field(default=None, description="promised_date: the new date as YYYY-MM-DD")
    delay_amount: float | None = Field(default=None, description="promised_date given only as a shift: the amount")
    delay_unit: Literal["days", "weeks", "business_days"] | None = Field(default=None)
    new_qty: float | None = Field(default=None, description="qty: the new ordered or shipped quantity")
    new_status: str | None = Field(default=None, description="status: short text such as 'shipped'")
    quote: str = Field(description="Verbatim sentence from the message that states the change")


class MessageChanges(BaseModel):
    """Changes found in one message (empty when the message holds none)."""

    message_id: str
    changes: list[RawChange] = Field(default_factory=list)


class Extraction(BaseModel):
    """Changes for each message of the batch."""

    messages: list[MessageChanges] = Field(default_factory=list)


def _msg_text(subject: str, body: str) -> str:
    return f"Subject: {subject}\n{body}"


def _msg_doc(ev: dict) -> ingest.Document:
    sid = "msg_" + hashlib.sha1(ev["message_id"].encode()).hexdigest()[:12]
    return ingest.text_document(_msg_text(ev.get("subject", ""), ev.get("body", "")), sid,
                                f"message {ev['message_id']}", f"message:{ev['message_id']}", kind="text")


def _model_id(ctx: RunContext) -> str:
    """Provider and model the run will use first (for the log fingerprint)."""
    try:
        role = config.env("KAYA_FORCE_ROLE") or ctx.spec.model_role
        chain = config.capabilities()["profiles"][ctx.profile]["chain"]
        return f"{role}:{chain[0]['provider']}:{chain[0]['model']}"
    except Exception:
        return f"{ctx.profile}:unknown"


def prepare(inp: Input, ctx: RunContext) -> Final | dict:
    """Baselines for new PO lines; stash the unprocessed messages."""
    path = core.state_path(inp.state_id)
    events = core.read_events(path)
    fp = core.fingerprint(ctx.profile, _model_id(ctx), inp.pos)
    header = next((e for e in events if e["type"] == "header"), None)
    if events and core.log_is_stale(header, fp):  # built by another profile/model or from changed POs: start fresh
        path.rename(path.with_name(f"{path.stem}.stale-{int(time.time())}.jsonl"))
        ctx.warn("the stored state was built under a different profile, model or PO data; a fresh log was started")
        events = []
    if not events:
        core.append_events(path, [fp])
        events = [fp]
    known = {(e["po_number"], str(e["line"])) for e in events if e["type"] == "baseline"}
    new_base = []
    for po in inp.pos:
        for line in po.lines:
            if (po.po_number, str(line.line)) not in known:
                known.add((po.po_number, str(line.line)))
                new_base.append(core.baseline_event(po, line))
    core.append_events(path, new_base)
    if not known:
        return Final(result=Result(), status="needs_review", reason="no purchase orders are known for this state",
                     question="Please provide the purchase orders to track.")
    done = {e["message_id"] for e in events if e["type"] == "message"}
    fresh, seen = [], set()
    for m in inp.messages:
        if m.message_id in done or m.message_id in seen:
            continue
        seen.add(m.message_id)
        fresh.append(m)
    ctx.facts["_path"], ctx.facts["_fresh"] = path, fresh
    return {}


def _po_table(path) -> str:  # noqa: ANN001
    rp = core.replay(core.read_events(path))
    return "\n".join(f"PO {s.po_number} line {s.line}: {s.description}; qty {s.qty:g}; promised "
                     f"{s.promised.isoformat() if s.promised else 'none'}; needed "
                     f"{s.need.isoformat() if s.need else 'unknown'}" for s in rp.lines.values())


def _extract(ctx: RunContext, path, batch) -> Extraction | None:  # noqa: ANN001
    body = "\n\n".join(f'<message id="{m.message_id}" received_at="{m.received_at}" from="{m.from_addr}">\n'
                       f"{_msg_text(m.subject, m.body)}\n</message>" for m in batch)
    user = (f"Purchase order lines now on record:\n{_po_table(path)}\n\nNew messages:\n\n{body}\n\n"
            "Return JSON for Extraction with one entry per message id above.")
    resp = ctx.llm([{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": user}],
                   result_model=Extraction, max_tokens=CALL_MAX_TOKENS, effort=CALL_EFFORT)
    return resp.parsed


def _validate(ctx: RunContext, raw: RawChange, msg, known_pos: set[str]) -> dict | None:  # noqa: ANN001
    """The change as a plain dict when its PO, quote and values check out; else None (with a warning)."""
    text = _msg_text(msg.subject, msg.body)
    if not any(k in core.norm_po(raw.po_number) for k in known_pos if k):
        ctx.warn(f"{msg.message_id}: PO {raw.po_number} is not one of the tracked POs; change ignored")
        return None
    if not quote_matches(raw.quote, text)[0]:
        ctx.warn(f"{msg.message_id}: a quoted change did not verify against the message and was dropped")
        return None
    ch = {"po_number": raw.po_number, "line": raw.line, "field": raw.field, "quote": raw.quote.strip()}
    if raw.field == "promised_date":
        if raw.new_date and core.date_in_quote(raw.new_date, raw.quote):
            ch["new_date"] = core.parse_date(raw.new_date).isoformat()
        elif raw.delay_amount is not None and raw.delay_unit:
            ch.update(delay_amount=raw.delay_amount, delay_unit=raw.delay_unit)
        else:
            ctx.warn(f"{msg.message_id}: the date {raw.new_date} is not stated in its quote; change dropped")
            return None
    elif raw.field == "qty":
        if raw.new_qty is None:
            return None
        ch["new_qty"] = raw.new_qty
    else:
        if not raw.new_status:
            return None
        ch["new_status"] = raw.new_status
    return ch


def run(inp: Input, ctx: RunContext) -> Final:
    """Process new messages in chunks, then rebuild the result from the whole log."""
    path, fresh = ctx.facts.pop("_path"), ctx.facts.pop("_fresh")
    failed = rejected = 0
    for i in range(0, len(fresh), CHUNK):
        batch = fresh[i:i + CHUNK]
        events = core.read_events(path)
        known = {core.norm_po(e["po_number"]) for e in events if e["type"] == "baseline"}
        ex = _extract(ctx, path, batch)
        if ex is None:
            failed += 1
            ctx.warn("the model gave no usable answer for a batch of messages; they were left unprocessed")
            continue
        by_id = {m.message_id: m for m in ex.messages}
        out = []
        for m in batch:
            found = by_id.get(m.message_id)
            raws = found.changes if found else []
            changes = [c for c in (_validate(ctx, r, m, known) for r in raws) if c]
            rejected += len(raws) - len(changes)
            out.append({"type": "message", "message_id": m.message_id, "received_at": m.received_at,
                        "from_addr": m.from_addr, "subject": m.subject, "body": m.body, "changes": changes})
        core.append_events(path, out)
    events = core.read_events(path)
    rp = core.replay(events)
    msg_events = {e["message_id"]: e for e in events if e["type"] == "message"}
    docs: dict[str, ingest.Document] = {}
    updates, findings = [], []
    for u in rp.updates:
        ev = msg_events[u["message_id"]]
        doc = docs.get(u["message_id"])
        if doc is None:
            doc = docs[u["message_id"]] = _msg_doc(ev)
            ctx.add_document(doc)
        unit = next((x for x in doc.units if quote_matches(u["quote"], x.text)[0]), doc.units[0])
        eid = ctx.add_evidence(doc.source_id, u["quote"], unit.locator, doc.title)
        updates.append(Update(po_number=u["po_number"], line=u["line"], field=u["field"], old=u["old"], new=u["new"],
                              message_id=u["message_id"], evidence_id=eid))
        what = {"promised_date": "promised date", "qty": "quantity", "status": "status"}[u["field"]]
        findings.append(ctx.finding(f"PO {u['po_number']} line {u['line']}: {what} changed from {u['old']} to "
                                    f"{u['new']} (message {u['message_id']})", [eid],
                                    0.8 if u["relative"] else 0.9, label=u["field"]))
    for d in rp.dropped:
        ctx.warn(d)
    slips = [Slip(**s) for s in rp.slips]
    chase = [ChaseEmail(**c) for c in (core.chase_email(s) for s in rp.lines.values()) if c]
    result = Result(updates=updates, slips=slips, chase_emails=chase, state_version=len([e for e in events if e['type'] != 'header']))
    if not updates:
        if rp.dropped or failed or rejected or (not fresh and not msg_events):
            return Final(result=result, status="needs_review", reason="no usable schedule change could be applied",
                         question="Which purchase order do the messages refer to, and what date did the supplier "
                                  "commit to?")
        return Final(result=result, status="not_found", reason="the messages contain no change to a promised date, "
                     "quantity or status of a tracked PO line")
    return Final(result=result, findings=findings)


def postprocess(final: Final, inp: Input, ctx: RunContext) -> Final:
    """Drop updates whose evidence did not verify (and the slips they caused)."""
    res = final.result
    if not isinstance(res, Result) or not res.updates:
        return final
    ok = ctx.verified_evidence_ids()
    bad = [u for u in res.updates if u.evidence_id not in ok]
    if bad:
        ctx.warn(f"{len(bad)} update(s) dropped: their quote could not be verified")
        res.updates = [u for u in res.updates if u.evidence_id in ok]
        gone = {(u.po_number, u.line, u.message_id) for u in bad if u.field == "promised_date"}
        res.slips = [s for s in res.slips if (s.po_number, s.line, s.message_id) not in gone]
    return final
