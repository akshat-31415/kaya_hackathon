"""Private-profile smoke test (run by scripts/deploy_private.sh).

1. In this process: switch to the private profile and check the network guard blocks a public address.
2. Start `python -m kaya serve --profile private` over stdio, list the tools, and call one specialist on a small
   bundled specification section with the local model.
3. Check that the envelope says profile "private" and that no violation was logged.
Exit code 0 on success. Use --list-only to skip the model call.
"""
from __future__ import annotations

import argparse
import asyncio
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kaya.engine import config, profile  # noqa: E402

PILOT = "spec_requirements_extractor"
SAMPLE = ROOT / "tests" / "fixtures" / "docs" / "mini_spec.SEC"


def _violation_count() -> int:
    path = config.runs_dir() / "private_violations.jsonl"
    return sum(1 for _ in path.open()) if path.is_file() else 0


def guard_probe() -> None:
    """The guard must refuse a public address (documentation-range IP, nothing is sent). Logs go to a temp dir."""
    import os
    import tempfile

    old = os.environ.get("KAYA_RUNS_DIR")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["KAYA_RUNS_DIR"] = tmp
        try:
            profile.apply_profile("private")
            try:
                socket.create_connection(("198.51.100.7", 80), timeout=2)
            except profile.PrivateModeViolation:
                pass
            else:
                raise SystemExit("FAIL: the network guard did not block a public address")
        finally:
            if old is None:
                os.environ.pop("KAYA_RUNS_DIR", None)
            else:
                os.environ["KAYA_RUNS_DIR"] = old
    print("ok   network guard blocks public addresses")


async def mcp_call(list_only: bool, timeout_s: int) -> None:
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    params = StdioServerParameters(command=sys.executable, args=["-m", "kaya", "serve", "--profile", "private"],
                                   cwd=str(ROOT), env={**__import__("os").environ, "KAYA_PROFILE": "private"})
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            print(f"ok   MCP server (private profile) lists {len(tools)} tools")
            if list_only:
                return
            res = await asyncio.wait_for(session.call_tool(PILOT, {"request": {"spec_doc": {"path": str(SAMPLE)}}}),
                                         timeout_s)
            if res.is_error:
                raise SystemExit(f"FAIL: tool call returned an error: {res.content}")
            env = res.structured_content or {}
            usage = env.get("usage") or {}
            print(f"ok   {PILOT} returned status={env.get('status')} profile={usage.get('profile')} "
                  f"model={usage.get('model')} latency={usage.get('latency_s')}s tokens={usage.get('input_tokens')}/"
                  f"{usage.get('output_tokens')}")
            if usage.get("profile") != "private":
                raise SystemExit("FAIL: the run did not use the private profile")
            if env.get("status") == "failed":
                raise SystemExit(f"FAIL: the run failed: {env.get('reason')}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list-only", action="store_true")
    ap.add_argument("--timeout", type=int, default=1500)
    a = ap.parse_args()
    guard_probe()
    start = _violation_count()
    asyncio.run(mcp_call(a.list_only, a.timeout))
    n = _violation_count() - start
    print(f"{'ok  ' if n == 0 else 'FAIL'} guard violations during the smoke run: {n}")
    return 0 if n == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
