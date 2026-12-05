"""run_specialist: input -> hooks.prepare -> LLM path -> hooks.postprocess -> grounding -> confidence -> Envelope.

Never raises for a bad run: errors, timeouts and quota problems become a `failed` (or `needs_review`) envelope, so an
MCP caller always gets a valid answer. Every run is stored in the run store.
"""
from __future__ import annotations

import json
import time
import traceback
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from kaya.engine import cache, confidence, config, grounding, ledger, loop, runstore
from kaya.engine.context import Final, RunContext
from kaya.engine.llm import LLMError, NoProviderAvailable, RunTimeout
from kaya.engine.profile import PrivateModeViolation, apply_profile
from kaya.engine.registry import get_spec
from kaya.schemas import Envelope, Handoff, Usage


def new_run_id(spec_id: str) -> str:
    """Run id: <spec_id>-<UTC timestamp>-<random>."""
    return f"{spec_id}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{uuid.uuid4().hex[:6]}"


def run_specialist(spec_id: str, request: dict | BaseModel, base_dir: str | Path | None = None,
                   run_id: str | None = None, timeout_s: float | None = None) -> Envelope:
    """Run one specialist on one request and return its Envelope (never raises for run errors)."""
    apply_profile()
    spec = get_spec(spec_id)
    run_id = run_id or new_run_id(spec_id)
    ctx = RunContext(spec, run_id, base_dir, timeout_s)
    created = ledger.now_iso()
    req = request.model_dump(mode="json") if isinstance(request, BaseModel) else request
    ctx.input_text = json.dumps(req, default=str)
    ctx.log("input", {"request": req, "profile": ctx.profile})
    try:
        inp = spec.Input.model_validate(req)
    except ValidationError as e:
        return _finish(ctx, created, req, _failed(f"input does not match the {spec_id} Input schema: {str(e)[:600]}"))
    try:
        final = _execute(spec, inp, ctx)
        env = _envelope(spec, ctx, final, created)
    except RunTimeout as e:
        env = _build(spec, ctx, created, _failed(f"timed out after {spec.timeout_s} s: {e}"))
    except (NoProviderAvailable, ledger.QuotaExceeded, cache.OfflineCacheMiss) as e:
        env = _build(spec, ctx, created, _failed(f"no model available: {e}"))
    except PrivateModeViolation as e:
        env = _build(spec, ctx, created, _failed(f"private-mode network violation: {e}"))
    except (LLMError, FileNotFoundError) as e:
        env = _build(spec, ctx, created, _failed(f"{type(e).__name__}: {e}"))
    except Exception as e:  # last resort: report, never crash the caller
        ctx.log("error", {"traceback": traceback.format_exc()[-4000:]})
        env = _build(spec, ctx, created, _failed(f"internal error: {type(e).__name__}: {str(e)[:300]}"))
    return _store(ctx, created, req, env)


def _execute(spec: Any, inp: BaseModel, ctx: RunContext) -> Final:
    hooks = spec.hooks()
    final: Final | None = None
    if hooks is not None and hasattr(hooks, "prepare"):
        out = hooks.prepare(inp, ctx)
        if isinstance(out, Final):
            final = out
        elif isinstance(out, dict):
            ctx.facts.update(out)
    if final is None:
        if hooks is not None and hasattr(hooks, "run"):
            final = hooks.run(inp, ctx)
        else:
            final = loop.default_run(inp, ctx)
    if hooks is not None and hasattr(hooks, "postprocess"):
        final = hooks.postprocess(final, inp, ctx) or final
    return final


def _failed(reason: str) -> Final:
    return Final(result=None, status="failed", reason=reason)


def _usage(spec: Any, ctx: RunContext) -> Usage:
    calls = ctx.calls
    last = calls[-1] if calls else None
    costs = [c.cost_usd for c in calls]
    if any(c is None for c in costs):
        ctx.warn("cost unknown for at least one model (not in config/pricing.yaml); counted as 0")
    return Usage(profile=ctx.profile, provider=last.provider if last else "none", model=last.model if last else "none",
                 effort=(last.effort if last else "none"), llm_calls=len(calls),
                 input_tokens=sum(c.input_tokens for c in calls), output_tokens=sum(c.output_tokens for c in calls),
                 web_searches=ctx.web_searches, pages_fetched=ctx.pages_fetched,
                 est_cost_usd=round(sum(c or 0.0 for c in costs), 6),
                 latency_s=round(sum(c.latency_s for c in calls) if calls and all(c.cache_hit for c in calls)
                                 else time.monotonic() - ctx.started, 2),
                 cache_hit=bool(calls) and all(c.cache_hit for c in calls))


def _envelope(spec: Any, ctx: RunContext, final: Final, created: str) -> Envelope:
    """Validate the result, ground evidence, apply confidence rules and decide the status."""
    if final.status != "failed" and final.result is not None:
        data = final.result.model_dump(mode="json") if isinstance(final.result, BaseModel) else final.result
        try:
            final.result = spec.Result.model_validate(data).model_dump(mode="json")
        except ValidationError as e:
            return _build(spec, ctx, created, _failed(f"result does not match the Result schema: {str(e)[:500]}"))
    return _build(spec, ctx, created, final)


def _build(spec: Any, ctx: RunContext, created: str, final: Final) -> Envelope:
    evidence, findings, gwarn = grounding.ground(ctx.evidence, final.findings, ctx.documents, ctx.input_text)
    findings = confidence.apply_finding_confidence(findings, evidence)
    warnings = list(dict.fromkeys(ctx.warnings + final.warnings + gwarn))
    if final.status == "failed":
        conf = 0.0
        status = "failed"
    else:
        conf = final.confidence if final.confidence is not None else confidence.envelope_confidence(
            findings, final.main_finding_ids)
        conf = round(max(0.0, min(1.0, conf)), 3)
        status = final.status or confidence.decide_status(conf, spec.confidence_threshold, final.blocking)
    if status == "ok":
        handoff = Handoff(needed=False)
    else:
        reason = final.reason or (f"confidence {conf} is below the threshold {spec.confidence_threshold}"
                                  if status == "needs_review" else status)
        question = final.question
        if status == "needs_review" and not question:
            question = f"Please check this {spec.name.lower()} result: {reason}."
        handoff = Handoff(needed=True, reason=reason, question_for_human=question)
    result = final.result if status != "failed" else None
    if isinstance(result, BaseModel):
        result = result.model_dump(mode="json")
    return Envelope(specialist=spec.id, specialist_version=spec.version, run_id=ctx.run_id, status=status,
                    confidence=conf, result=result, findings=findings, evidence=evidence, handoff=handoff,
                    warnings=warnings, usage=_usage(spec, ctx), created_at=created)


def _finish(ctx: RunContext, created: str, req: Any, final: Final) -> Envelope:
    return _store(ctx, created, req, _build(ctx.spec, ctx, created, final))


def _store(ctx: RunContext, created: str, req: Any, env: Envelope) -> Envelope:
    try:
        runstore.save_run(ctx.run_id, ctx.spec.id, env.status, created, req, env.model_dump(mode="json"))
    except Exception:  # the store must never break a run
        pass
    return env


def profile_name() -> str:
    """Active profile (for callers that print it)."""
    return config.profile()
