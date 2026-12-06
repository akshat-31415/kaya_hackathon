"""A citable text of an upstream result, and the facts the model may use (shared by #19 and #20).

The upstream result (a bid_leveling Result, optionally with prequalification results) arrives as JSON, not as a
document. `FactBook` writes it as a text document with one entry per line (so a quote never straddles two chunks),
registers that document for the run, and hands out facts: a sentence Python wrote from an entry, with the ids of the
entries it comes from. The model cites fact ids; Python turns them into evidence (a verbatim line of the document).
The document is the result exactly as received, never modified.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from kaya.engine import ingest
from kaya.engine.context import RunContext


@dataclass
class Fact:
    """A fact sentence for the model, with the input lines it rests on."""

    id: str
    text: str
    lines: list[int] = field(default_factory=list)


class FactBook:
    """Input lines (the citable document) and facts derived from them."""

    def __init__(self, title: str):
        self.title = title
        self.lines: list[str] = []
        self.facts: dict[str, Fact] = {}
        self._doc: ingest.Document | None = None
        self._starts: list[int] = []

    def add_line(self, label: str, payload: object) -> int:
        """Add one entry of the input as a line `label: <json>`; returns its line number."""
        self.lines.append(f"{label}: {json.dumps(payload, ensure_ascii=False)}")
        return len(self.lines) - 1

    def add_fact(self, text: str, lines: list[int]) -> str:
        """Register a fact sentence resting on input lines; returns its id (K1, K2, ...)."""
        fid = f"K{len(self.facts) + 1}"
        self.facts[fid] = Fact(fid, text, list(lines))
        return fid

    def register(self, ctx: RunContext) -> None:
        """Build the document and make it citable in this run (call once, after all lines are added)."""
        text = "\n".join(self.lines)
        sid = ingest.source_id_for(text.encode("utf-8"))
        self._doc = ingest.text_document(text, sid, self.title, self.title)
        ctx.add_document(self._doc)
        pos = 0
        for ln in self.lines:
            self._starts.append(pos)
            pos += len(ln) + 1

    def evidence_ids(self, ctx: RunContext, fact_ids: list[str]) -> list[str]:
        """Evidence ids (one per input line) for the facts the model cited; unknown fact ids are ignored."""
        assert self._doc is not None
        out: list[str] = []
        for fid in fact_ids:
            f = self.facts.get(fid)
            if f is None:
                continue
            for i in f.lines:
                start = self._starts[i]
                ev = ctx.add_evidence(self._doc.source_id, self.lines[i][:500],
                                      {"char_start": start, "char_end": start + len(self.lines[i])}, self.title)
                if ev not in out:
                    out.append(ev)
        return out

    @property
    def document(self) -> ingest.Document:
        """The registered document (after `register`)."""
        assert self._doc is not None
        return self._doc

    def span(self, line: int) -> dict:
        """Locator (character range) of an input line (after `register`)."""
        return {"char_start": self._starts[line], "char_end": self._starts[line] + len(self.lines[line])}

    def facts_text(self) -> str:
        """The facts as lines for the prompt."""
        return "\n".join(f"{f.id}: {f.text}" for f in self.facts.values())
