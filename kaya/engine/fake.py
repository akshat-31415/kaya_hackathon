"""FakeLLM: serves recorded responses so tests (and the MCP smoke test) never call a real model.

Fixture files (JSON) hold `{"rules": [rule, ...]}`. A rule matches a call when every condition it gives holds:
- "specialist": the specialist id making the call;
- "result_model": the class name of the requested result model (prefix match, e.g. "FinalAnswer");
- "phase": "tools" (a tool-phase call) or "final" (a structured call);
- "match": a substring that must occur in the text of the messages;
- "after_tool": true -> only once a tool result is in the messages.
The first matching rule wins. Its "response" is {"content": str, "tool_calls": [{"name", "arguments"}],
"parsed": {...}} (parsed = the result-model JSON). Set KAYA_FAKE_LLM=<dir or file> to install it in a process
started by `python -m kaya` (the MCP smoke test does this).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from kaya.engine.llm import LLMError


class FakeLLM:
    """Recorded-response backend for llm.set_fake()."""

    def __init__(self, path: str | Path | None = None, rules: list[dict] | None = None):
        self.rules: list[dict] = list(rules or [])
        self.calls: list[dict] = []
        if path:
            p = Path(path)
            files = sorted(p.glob("*.json")) if p.is_dir() else [p]
            for f in files:
                self.rules += json.loads(f.read_text()).get("rules", [])

    def add(self, response: dict, **conditions: Any) -> None:
        """Add a rule in code: fake.add({"parsed": {...}}, specialist="x", phase="final")."""
        self.rules.insert(0, {**conditions, "response": response})

    def __call__(self, role: str, messages: list, tools: list | None, result_model: Any,
                 specialist: str | None = None) -> dict:
        text = json.dumps(messages, default=str)
        phase = "final" if result_model is not None else "tools"
        name = result_model.__name__ if result_model is not None else ""
        after_tool = any(m.get("role") == "tool" for m in messages)
        self.calls.append({"role": role, "specialist": specialist, "phase": phase, "result_model": name})
        for r in self.rules:
            if r.get("specialist") and r["specialist"] != specialist:
                continue
            if r.get("result_model") and not name.startswith(r["result_model"]):
                continue
            if r.get("phase") and r["phase"] != phase:
                continue
            if r.get("match") and r["match"] not in text:
                continue
            if r.get("after_tool") is not None and bool(r["after_tool"]) != after_tool:
                continue
            resp = r["response"]
            return resp(messages) if callable(resp) else resp
        raise LLMError(f"FakeLLM: no fixture for specialist={specialist} phase={phase} result_model={name}")


def install_from_env() -> None:
    """Install a FakeLLM when KAYA_FAKE_LLM points at a fixture dir or file."""
    from kaya.engine import config, llm

    path = config.env("KAYA_FAKE_LLM")
    if path:
        llm.set_fake(FakeLLM(path))
