"""MCP server over stdio: one tool per active specialist, plus list_specialists and get_run (plan.md section 8 item 9).

Never write to stdout here: stdout is the MCP protocol channel. Logs go to stderr.
Relative document paths in requests resolve against the server's working directory.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, Field

from kaya.engine import registry, runstore
from kaya.engine.profile import apply_profile
from kaya.engine.runner import run_specialist
from kaya.schemas import Envelope

INSTRUCTIONS = (
    "Kaya procurement specialists. Each tool takes one structured `request` and returns an Envelope: status "
    "(ok | needs_review | not_found | failed), confidence, a structured result, findings with evidence (verbatim "
    "quotes with locators; `verified` is set by the server's grounding check) and a handoff question when a person "
    "must decide. Call list_specialists to see what each tool does and its input schema; get_run returns a stored run "
    "with its step log."
)


class ListRequest(BaseModel):
    include_beta: bool = Field(default=False, description="Also list beta specialists")


class SpecialistInfo(BaseModel):
    id: str
    number: int
    name: str
    tier: int
    status: str
    version: str
    description: str
    consumes: list[str] = []
    input_schema: dict


class SpecialistList(BaseModel):
    specialists: list[SpecialistInfo]


class GetRunRequest(BaseModel):
    run_id: str = Field(description="run_id from an Envelope")


class RunRecord(BaseModel):
    found: bool
    run: dict | None = None


def _tool_for(spec: Any) -> Callable:
    def tool(request):  # type: ignore[no-untyped-def]
        data = request.model_dump(mode="json") if isinstance(request, BaseModel) else request
        return run_specialist(spec.id, data, base_dir=Path.cwd())

    tool.__name__ = spec.id
    tool.__doc__ = " ".join(spec.description.split())
    tool.__annotations__ = {"request": spec.Input, "return": Envelope}
    return tool


def list_specialists(request: ListRequest) -> SpecialistList:
    """List the specialists this server exposes: id, tier, description and input JSON schema."""
    specs = registry.active_specs(with_beta=request.include_beta or None)
    return SpecialistList(specialists=[SpecialistInfo(**registry.describe(s)) for s in specs])


def get_run(request: GetRunRequest) -> RunRecord:
    """Return a stored run: its envelope plus the step log."""
    run = runstore.get_run(request.run_id)
    return RunRecord(found=run is not None, run=run)


def build_server():
    """Create the MCPServer with one tool per exposed specialist."""
    from mcp.server.mcpserver import MCPServer

    server = MCPServer("kaya-procurement", instructions=INSTRUCTIONS)
    for spec in registry.active_specs():
        try:
            server.add_tool(_tool_for(spec), name=spec.id, description=" ".join(spec.description.split()))
        except Exception as e:  # one bad specialist must not stop the server
            print(f"[kaya.mcp] could not register {spec.id}: {type(e).__name__}: {e}", file=sys.stderr)
    server.add_tool(list_specialists, name="list_specialists", description=list_specialists.__doc__)
    server.add_tool(get_run, name="get_run", description=get_run.__doc__)
    return server


def serve(profile: str | None = None) -> None:
    """Run the MCP server over stdio."""
    active = apply_profile(profile)
    names = [s.id for s in registry.active_specs()]
    print(f"[kaya.mcp] profile={active}; serving {len(names)} specialists: {', '.join(names)}", file=sys.stderr)
    build_server().run("stdio")
