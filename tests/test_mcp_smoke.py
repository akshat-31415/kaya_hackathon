"""MCP smoke test: start `python -m kaya serve` over stdio with the FakeLLM, list tools, call the pilot."""
from __future__ import annotations

import asyncio
import os
import sys

from conftest import LLM_FIXTURES, MINI_SPEC

from kaya.engine import config
from kaya.schemas import Envelope

PILOT = "spec_requirements_extractor"


def _server_env(tmp_path, profile: str = "cloud") -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("KAYA_")}
    env.update({"KAYA_OFFLINE": "1", "KAYA_NO_DOTENV": "1", "KAYA_FAKE_LLM": str(LLM_FIXTURES),
                "KAYA_INCLUDE_BETA": "1", "KAYA_PROFILE": profile, "KAYA_RUNS_DIR": str(tmp_path / "runs"),
                "KAYA_CACHE_DIR": str(tmp_path / "cache"), "KAYA_LEDGER_TAG": "tests",
                "PYTHONPATH": str(config.repo_root())})
    return env


async def _session(tmp_path, profile: str) -> tuple[list, dict, dict]:
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    params = StdioServerParameters(command=sys.executable, args=["-m", "kaya", "serve"],
                                   cwd=str(config.repo_root()), env=_server_env(tmp_path, profile))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            res = await session.call_tool(PILOT, {"request": {"spec_doc": {"path": str(MINI_SPEC)}}})
            assert not res.is_error, res.content
            env = res.structured_content
            run = await session.call_tool("get_run", {"request": {"run_id": env["run_id"]}})
            return tools, env, run.structured_content


def test_mcp_lists_tools_and_calls_pilot(tmp_path):
    tools, env, run = asyncio.run(asyncio.wait_for(_session(tmp_path, "cloud"), timeout=120))
    names = {t.name for t in tools}
    assert {PILOT, "list_specialists", "get_run"} <= names
    pilot = next(t for t in tools if t.name == PILOT)
    assert "request" in pilot.input_schema.get("properties", {})
    envelope = Envelope.model_validate(env)
    assert envelope.status == "ok" and envelope.result["requirements"]
    assert all(e.verified for e in envelope.evidence)
    assert run["found"] and run["run"]["envelope"]["run_id"] == envelope.run_id


def test_mcp_private_profile_smoke(tmp_path):
    """Same call in the private profile: the network guard is on and the FakeLLM answers (no network needed)."""
    tools, env, _ = asyncio.run(asyncio.wait_for(_session(tmp_path, "private"), timeout=120))
    envelope = Envelope.model_validate(env)
    assert envelope.usage.profile == "private"
    assert envelope.status == "ok"
