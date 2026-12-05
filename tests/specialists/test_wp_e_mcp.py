"""MCP smoke for the WP-E specialists: each returns a valid envelope over stdio with the FakeLLM."""
from __future__ import annotations

import asyncio
import sys

from conftest import LLM_FIXTURES
from test_mcp_smoke import _server_env

from kaya.engine import config
from kaya.schemas import Envelope

DOC = ("Quartz Fixture Co data sheet.\nModel QF-1 weighs 12 kg.\nThe QF-1 is listed to UL 100.\n"
       "The QF-1 is made in Portugal.\n")
ITEM = {"item_key": "qf-1", "description": "fixture", "manufacturer": "Quartz Fixture Co", "model": "QF-1"}


async def _calls(tmp_path, doc: str) -> dict:
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    params = StdioServerParameters(command=sys.executable, args=["-m", "kaya", "serve"],
                                   cwd=str(config.repo_root()), env=_server_env(tmp_path))
    reqs = [{"req_id": "R1", "section_ref": "1", "text": "weight", "category": "dimension", "parameter": "weight",
             "value": "20", "unit": "kg", "comparator": "max", "mandatory": True}]
    calls = {"certification_check": {"product": ITEM, "claimed": ["UL 100", "FM Approved"], "docs": [{"path": doc}]},
             "country_of_origin_check": {"product": ITEM, "docs": [{"path": doc}]},
             "product_equivalents_finder": {"specified": {"category": "fixture"}, "requirements": reqs,
                                            "candidates": [{"path": doc}], "use_web": False}}
    out = {}
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            names = {t.name for t in (await session.list_tools()).tools}
            assert set(calls) <= names
            for name, req in calls.items():
                res = await session.call_tool(name, {"request": req})
                assert not res.is_error, res.content
                out[name] = res.structured_content
    return out


def test_wp_e_over_mcp(tmp_path):
    f = tmp_path / "sheet.txt"
    f.write_text(DOC)
    out = asyncio.run(asyncio.wait_for(_calls(tmp_path, str(f)), timeout=180))
    env = {k: Envelope.model_validate(v) for k, v in out.items()}
    assert env["certification_check"].result["certs"][0]["status"] == "confirmed"
    assert env["country_of_origin_check"].result["origin"] == "Portugal"
    alt = env["product_equivalents_finder"].result["alternatives"][0]
    assert alt["model"] == "QF-1" and alt["per_requirement"][0]["status"] == "meets"
    for e in env.values():
        assert e.status == "ok" and e.evidence and all(x.verified for x in e.evidence)
