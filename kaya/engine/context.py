"""Run context handed to specialist hooks, and the `Final` answer they return.

Hooks never build envelopes, verify evidence or assign confidence themselves: they register evidence through
`ctx.add_evidence(...)`, create findings through `ctx.finding(...)`, call the model through `ctx.llm(...)`, and return
a `Final`. The runner then grounds the evidence, applies confidence rules and builds the Envelope.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from kaya.engine import config, ingest, runstore
from kaya.engine.llm import CallUsage, LLMError, LLMResponse, complete
from kaya.schemas import DocumentRef, Evidence, Finding, Locator


@dataclass
class Final:
    """What a specialist produces before grounding.

    status: None lets the engine decide (ok if confidence >= threshold and nothing blocks, else needs_review);
    "needs_review", "not_found" or "failed" force that status (give `reason`, and `question` for needs_review).
    confidence: None uses the mean confidence of the findings (or of `main_finding_ids`).
    blocking: True forces needs_review even with high confidence.
    """

    result: BaseModel | dict | None
    findings: list[Finding] = field(default_factory=list)
    status: str | None = None
    confidence: float | None = None
    reason: str | None = None
    question: str | None = None
    warnings: list[str] = field(default_factory=list)
    blocking: bool = False
    main_finding_ids: list[str] | None = None


class PrivateCallBudgetExceeded(LLMError):
    """A private-profile run tried to make more model calls than settings private.max_llm_calls allows."""


class RunContext:
    """Everything a specialist run needs: inputs, documents, evidence, the model, the run log."""

    def __init__(self, spec: Any, run_id: str, base_dir: str | Path | None, timeout_s: float | None = None):
        self.spec = spec
        self.run_id = run_id
        self.base_dir = Path(base_dir) if base_dir else Path.cwd()
        self.profile = config.profile()
        self.started = time.monotonic()
        run_timeout = float(timeout_s or getattr(spec, "timeout_s", 420) or 420)
        if self.profile == "private" and not timeout_s:  # the local CPU model needs minutes per call
            run_timeout = max(run_timeout, float(config.settings().get("private", {}).get("run_timeout_s", 1800)))
        self.deadline = self.started + run_timeout
        self.documents: dict[str, ingest.Document] = {}
        self.evidence: list[Evidence] = []
        self.warnings: list[str] = []
        self.facts: dict[str, Any] = {}
        self.calls: list[CallUsage] = []
        self.web_searches = 0
        self.pages_fetched = 0
        self.allowed_urls: set[str] = set()
        self.input_text = ""
        self._step = 0
        self._inflight = 0
        self._lock = threading.Lock()
        self._finding_n = 0

    # ---------------------------------------------------------------- documents
    def ingest(self, ref: DocumentRef | dict | str) -> ingest.Document:
        """Ingest a document (path relative to the case/base dir) and make it citable in this run."""
        doc = ingest.ingest(ref, self.base_dir)
        self.documents[doc.source_id] = doc
        return doc

    def add_document(self, doc: ingest.Document) -> None:
        """Make an already-built document (e.g. a fetched web page) citable in this run."""
        ingest.register(doc)
        self.documents[doc.source_id] = doc

    # ---------------------------------------------------------------- evidence and findings
    def add_evidence(self, source_id: str, quote: str, locator: Locator | dict | None = None,
                     title: str | None = None) -> str:
        """Register a quote from a source and return its evidence id ("E1", ...). Duplicates reuse the id.

        The quote must be verbatim text of the source at the locator; the grounding validator checks it later
        (verified is never set here). Quotes are cut to 500 characters.
        """
        loc = locator if isinstance(locator, Locator) else Locator(**(locator or {}))
        quote = (quote or "").strip()[:500]
        for e in self.evidence:
            if e.source_id == source_id and e.quote == quote and e.locator == loc:
                return e.id
        doc = self.documents.get(source_id) or ingest.get_registered(source_id)
        ev = Evidence(id=f"E{len(self.evidence) + 1}", source_id=source_id,
                      source_title=title or (doc.title if doc else source_id), locator=loc, quote=quote)
        self.evidence.append(ev)
        return ev.id

    def evidence_from_unit(self, doc: ingest.Document, unit: ingest.Unit, quote: str | None = None) -> str:
        """Evidence for a whole unit (a CSV row, a spec paragraph, a page) or a quote inside it."""
        return self.add_evidence(doc.source_id, quote if quote is not None else unit.text, unit.locator, doc.title)

    def finding(self, claim: str, evidence_ids: list[str], confidence: float, label: str | None = None,
                entities: list[str] | None = None) -> Finding:
        """Create a Finding with the next id ("F1", ...)."""
        self._finding_n += 1
        return Finding(id=f"F{self._finding_n}", claim=claim, label=label, confidence=float(confidence),
                       evidence_ids=list(evidence_ids), entities=list(entities or []))

    def verified_evidence_ids(self) -> set[str]:
        """Ids of the evidence registered so far that grounding verifies now (for postprocess: drop or null Result
        items that cite unverified evidence before the engine builds the envelope)."""
        from kaya.engine import grounding

        return {e.id for e in self.evidence if grounding.verify_one(e, self.documents)[0]}

    def warn(self, msg: str) -> None:
        """Add a warning to the envelope."""
        self.warnings.append(msg)

    # ---------------------------------------------------------------- model
    def llm(self, messages: list[dict], result_model: type[BaseModel] | None = None, tools: list[dict] | None = None,
            role: str | None = None, effort: str | None = None, max_tokens: int | None = None) -> LLMResponse:
        """One model call with this run's role, effort, deadline and usage accounting (see llm.complete)."""
        role = config.env("KAYA_FORCE_ROLE") or role or getattr(self.spec, "model_role", "main")
        if self.profile == "private":
            budget = int(config.settings().get("private", {}).get("max_llm_calls", 2))
            with self._lock:
                if budget > 0 and len(self.calls) + self._inflight >= budget:
                    raise PrivateCallBudgetExceeded(
                        f"private profile allows at most {budget} model calls per run (settings private.max_llm_calls)")
                self._inflight += 1
        effort = effort or getattr(self.spec, "effort", None)
        if role == "light" and effort is None:
            effort = "low"
        self.log("llm_request", {"role": role, "messages": len(messages), "tools": len(tools or []),
                                 "result_model": result_model.__name__ if result_model else None,
                                 "est_tokens": ingest.estimate_tokens(str(messages))})
        try:
            resp = complete(role, messages, tools=tools, result_model=result_model, effort=effort,
                            max_tokens=max_tokens or getattr(self.spec, "max_tokens", 8000),
                            specialist=getattr(self.spec, "id", None), deadline=self.deadline)
        finally:
            if self.profile == "private":
                with self._lock:
                    self._inflight -= 1
        with self._lock:
            self.calls.append(resp.usage)
            self.warnings.extend(resp.warnings)
        self.log("llm_response", {"provider": resp.usage.provider, "model": resp.usage.model,
                                  "finish_reason": resp.finish_reason, "tool_calls": len(resp.tool_calls),
                                  "input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens,
                                  "latency_s": resp.usage.latency_s, "cache_hit": resp.usage.cache_hit,
                                  "prompt_eval_s": resp.usage.prompt_eval_s, "eval_s": resp.usage.eval_s,
                                  "content": resp.content[:2000]})
        return resp

    def remaining_s(self) -> float:
        """Seconds left before the run's timeout."""
        return self.deadline - time.monotonic()

    # ---------------------------------------------------------------- run log
    def log(self, kind: str, data: dict) -> None:
        """Append a step to the run store (never raises)."""
        with self._lock:
            self._step += 1
            step = self._step
        try:
            runstore.add_step(self.run_id, step, kind, data)
        except Exception:  # logging must never break a run
            pass
