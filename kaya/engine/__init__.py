"""Kaya engine: LLM access, ingestion, grounding, confidence, run store, registry (plan.md section 8)."""
from __future__ import annotations


def run_specialist(spec_id: str, request, base_dir=None, run_id=None, timeout_s=None):
    """Run one specialist and return its Envelope (see kaya.engine.runner.run_specialist)."""
    from kaya.engine.runner import run_specialist as _run

    return _run(spec_id, request, base_dir=base_dir, run_id=run_id, timeout_s=timeout_s)
