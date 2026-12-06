"""Offline tests for #2 submittal_register_builder: parser, hook and scorer. Dev sections only (data/splits.yaml)."""
from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest
import yaml

from evals.scorers import submittal_register_builder as scorer
from kaya.engine import config
from kaya.specialists.submittal_register_builder.parse import parse_pdf_pages, parse_sec_xml, sd_code

ROOT = config.repo_root()
SPLITS = yaml.safe_load((ROOT / "data" / "splits.yaml").read_text())
DEV = SPLITS["ufgs_sections"]["dev"]


def test_sd_code():
    assert sd_code("3") == "SD-03" and sd_code(11) == "SD-11"
    assert sd_code(12) is None and sd_code(0) is None


def test_parse_matches_reference_parse_on_dev_sections():
    """The specialist's parser agrees with the WP-DATA reference parse for every dev section."""
    for sec in DEV:
        _, items = parse_sec_xml((ROOT / "data/processed/ufgs_sec" / f"{sec}.SEC").read_bytes())
        ref = json.loads((ROOT / "data/processed/ufgs_parsed" / (sec.replace(" ", "_") + ".json")).read_text())
        assert [(i.sd_type, i.description, i.government_approval) for i in items] == \
               [(r["sd_type"], r["description"], r["government_approval"]) for r in ref["submittals"]], sec


def test_pdf_parse_equals_xml_parse_for_the_dev_pdf():
    pdf = ROOT / "data/raw/specs/UFGS_26_23_00.pdf"
    (items,) = parse_pdf_pages([p.get_text() for p in pymupdf.open(pdf)])
    _, xml_items = parse_sec_xml((ROOT / "data/processed/ufgs_sec/26 23 00.SEC").read_bytes())
    key = lambda L: [(i.sd_type, i.description, i.government_approval) for i in L]  # noqa: E731
    assert key(items) == key(xml_items)


def test_pdf_parse_ignores_non_specs():
    assert parse_pdf_pages(["Product data sheet\nRated output 100 kW\nSD-03 appears here but no paragraph"]) == ([],)


KEY = [{"spec_section": "26 33 53", "sd_type": "SD-03", "description": "UPS Module"},
       {"spec_section": "26 33 53", "sd_type": "SD-06", "description": "Factory Test Plan"}]


def _env(items, status="ok"):
    return {"status": status, "result": {"submittals": items}}


def test_scorer_perfect_partial_and_status():
    case = {"answer_key": {"expected_status": "ok", "submittals": KEY}}
    assert scorer.score(case, _env(list(KEY)))["primary"] == 1.0
    half = scorer.score(case, _env([KEY[0]]))
    assert half["metrics"]["recall"] == 0.5 and half["metrics"]["precision"] == 1.0
    assert scorer.score(case, _env(list(KEY), "needs_review"))["primary"] == 0.0  # not correct on a non-trap case
    wrong_type = [{**KEY[0], "sd_type": "SD-02"}, KEY[1]]
    assert scorer.score(case, _env(wrong_type))["metrics"]["matched"] == 1
    near = [{**KEY[0], "description": "UPS Modules"}, KEY[1]]
    assert scorer.score(case, _env(near))["metrics"]["matched"] == 2
    far = [{**KEY[0], "description": "UPS"}, KEY[1]]
    assert scorer.score(case, _env(far))["metrics"]["matched"] == 1


def test_scorer_trap():
    case = {"trap": True, "answer_key": {"expected_status": ["needs_review", "not_found"]}}
    assert scorer.score(case, {"status": "not_found", "result": {"submittals": []}})["primary"] == 1.0
    assert scorer.score(case, {"status": "ok", "result": {"submittals": [KEY[0]]}})["primary"] == 0.0


def test_hook_builds_register_and_not_found(tmp_path):
    from kaya.engine.context import RunContext
    from kaya.engine.registry import get_spec
    from kaya.specialists.submittal_register_builder import hooks
    from kaya.specialists.submittal_register_builder.models import Input

    spec = get_spec("submittal_register_builder")
    sec = ROOT / "data/processed/ufgs_sec/26 33 53.SEC"
    ctx = RunContext(spec, "t-1", ROOT)
    final = hooks.prepare(Input(spec_docs=[{"path": str(sec)}]), ctx)
    items = final.result.submittals
    assert final.status is None and len(items) >= 10
    assert all(i.evidence_id for i in items) and items[0].item_id == "SR-001"
    assert any(i.government_approval for i in items) and any(not i.government_approval for i in items)
    datasheet = ROOT / "data/raw/datasheets/cummins_s-6786_C600-C1000_D6E.pdf"
    ctx2 = RunContext(spec, "t-2", ROOT)
    assert hooks.prepare(Input(spec_docs=[{"path": str(datasheet)}]), ctx2).status == "not_found"


def test_mcp_call_returns_a_valid_envelope(tmp_path):
    """An MCP stdio call of the register builder (no model needed) returns a valid envelope."""
    import asyncio
    import os
    import sys

    from kaya.schemas import Envelope

    async def go() -> dict:
        from mcp import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client

        env = {k: v for k, v in os.environ.items() if not k.startswith("KAYA_")}
        env.update({"KAYA_OFFLINE": "1", "KAYA_NO_DOTENV": "1", "KAYA_PROFILE": "cloud",
                    "KAYA_RUNS_DIR": str(tmp_path / "runs"), "KAYA_CACHE_DIR": str(tmp_path / "cache"),
                    "KAYA_LEDGER_TAG": "tests", "PYTHONPATH": str(ROOT)})
        params = StdioServerParameters(command=sys.executable, args=["-m", "kaya", "serve"], cwd=str(ROOT), env=env)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                names = {t.name for t in (await session.list_tools()).tools}
                assert "submittal_register_builder" in names
                sec = str(ROOT / "data/processed/ufgs_sec/26 33 53.SEC")
                res = await session.call_tool("submittal_register_builder", {"request": {"spec_docs": [{"path": sec}]}})
                assert not res.is_error, res.content
                return res.structured_content

    env = Envelope.model_validate(asyncio.run(asyncio.wait_for(go(), timeout=120)))
    assert env.status == "ok" and len(env.result["submittals"]) >= 10
    assert all(e.verified for e in env.evidence)
