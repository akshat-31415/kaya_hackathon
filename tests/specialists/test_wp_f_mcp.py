"""MCP smoke for the WP-F specialists: each returns a valid envelope over stdio with the FakeLLM."""
from __future__ import annotations

import asyncio
import sys

from test_mcp_smoke import _server_env

from kaya.engine import config
from kaya.schemas import Envelope

PO = {"po_number": "PO-9", "vendor": {"name": "Quartzline Works"}, "lines": [
    {"line": "1", "item_key": "k1", "description": "pump 25 hp, model AB-100", "qty": 4, "unit_price": 100.0,
     "promised_date": "2027-03-01", "need_date": "2027-03-05"}]}


def _docs(tmp_path) -> dict:
    files = {"quote.txt": "Quote from Quartzline Works\n1 pump 25 hp AB-100 qty 4 price 100.00 amount 400.00\n",
             "po.txt": "PO from Quartzline Works\n1 pump 25 hp AB-100 qty 5 price 100.00 amount 500.00\n",
             "delivery.txt": "Delivery ticket Quartzline Works\n1 pump 25 hp AB-100 qty 4\n",
             "invoice.txt": "Invoice Quartzline Works for PO-9\n1 pump 25 hp AB-100 qty 4 price 100.00 amount 400.00\n"
                            "Total 400.00\n"}
    for n, t in files.items():
        (tmp_path / n).write_text(t)
    return {n: str(tmp_path / n) for n in files}


async def _calls(tmp_path) -> dict:
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    p = _docs(tmp_path)
    params = StdioServerParameters(command=sys.executable, args=["-m", "kaya", "serve"], cwd=str(config.repo_root()),
                                   env=_server_env(tmp_path))
    calls = {
        "item_record_linker": {"records": [
            {"system": "spec", "record_id": "A", "text": "Furnish pump rated 25 hp", "attributes": {
                "item_key": "ka", "description": "pump", "rating_value": 25, "rating_unit": "hp"}},
            {"system": "po", "record_id": "B", "text": "Quartzline Works pump 25 hp", "attributes": {
                "item_key": "kb", "description": "pump", "manufacturer": "Quartzline Works", "rating_value": 25,
                "rating_unit": "hp"}}]},
        "expediting_tracker": {"state_id": "mcp-f-test", "pos": [PO], "messages": [
            {"message_id": "m1", "received_at": "2027-01-12T09:00:00Z", "from_addr": "s@q.example",
             "subject": "Quartzline PO-9", "body": "Hello, delivery moves to March 20, 2027."}]},
        "quote_po_reconciler": {"quote_doc": {"path": p["quote.txt"]}, "po_doc": {"path": p["po.txt"]}},
        "delivery_document_matcher": {"delivery_doc": {"path": p["delivery.txt"]}, "pos": [PO]},
        "invoice_three_way_match": {"invoice_doc": {"path": p["invoice.txt"]}, "po": PO,
                                    "receipt": {"lines": [{"po_line": "1", "qty_received": 4}]}},
    }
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


def test_wp_f_over_mcp(tmp_path):
    out = asyncio.run(asyncio.wait_for(_calls(tmp_path), timeout=240))
    env = {k: Envelope.model_validate(v) for k, v in out.items()}
    assert env["item_record_linker"].result["clusters"][0]["member_ids"] == ["A", "B"]
    assert env["expediting_tracker"].result["updates"][0]["new"] == "2027-03-20"
    assert env["quote_po_reconciler"].result["mismatches"][0]["field"] == "qty"
    assert env["delivery_document_matcher"].result["lines"][0]["status"] == "match"
    assert env["invoice_three_way_match"].result["approve"] is True
    for name, e in env.items():
        assert e.status == "ok", (name, e.handoff, e.warnings)
        assert e.evidence and all(x.verified for x in e.evidence), name
