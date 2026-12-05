"""Tools offered to the model in the tool phase. Each tool = a Pydantic argument model + a Python function.

Built-in tools (named in spec.yaml `tools:`): read_document, search_documents, get_table, calculator, and from
webtools.py web_search, web_fetch. A specialist adds its own in `kaya/specialists/<id>/tools.py` as a module-level
list `TOOLS = [Tool(...), ...]`. Arguments are validated with the Pydantic model before the function runs; a
validation error goes back to the model as {"error": ...} so it can retry.
"""
from __future__ import annotations

import ast
import json
import math
import operator
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, Field, ValidationError

from kaya.engine import ingest
from kaya.engine.jsonschema import flatten

MAX_TOOL_RESULT_CHARS = 24000


@dataclass
class Tool:
    """A tool: name, description for the model, argument model, and fn(args, ctx) -> JSON-serialisable result."""

    name: str
    description: str
    args_model: type[BaseModel]
    fn: Callable[[Any, Any], Any]

    def schema(self) -> dict:
        """OpenAI-format tool schema with a flattened, portable parameter schema."""
        params = flatten(self.args_model)
        params.setdefault("properties", {})
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                 "parameters": params}}

    def run(self, arguments: str | dict, ctx: Any) -> dict:
        """Validate the arguments and run the tool; errors come back as {"error": ...}."""
        try:
            raw = json.loads(arguments) if isinstance(arguments, str) else (arguments or {})
            args = self.args_model.model_validate(raw)
        except (ValidationError, json.JSONDecodeError) as e:
            return {"error": f"invalid arguments for {self.name}: {str(e)[:800]}"}
        try:
            out = self.fn(args, ctx)
        except Exception as e:  # report tool failures to the model instead of crashing the run
            return {"error": f"{type(e).__name__}: {str(e)[:500]}"}
        return out if isinstance(out, dict) else {"result": out}


def result_text(out: dict) -> str:
    """Tool result as JSON text for the model, truncated to MAX_TOOL_RESULT_CHARS."""
    text = json.dumps(out, ensure_ascii=False, default=str)
    return text if len(text) <= MAX_TOOL_RESULT_CHARS else text[:MAX_TOOL_RESULT_CHARS] + '..."(truncated)"'


# ------------------------------------------------------------------ read_document

class ReadDocumentArgs(BaseModel):
    source_id: str = Field(description="source_id of a document given in this run")
    pages: list[int] | None = Field(default=None, description="1-based PDF pages to read")
    sections: list[str] | None = Field(default=None, description="Spec paragraph refs to read, e.g. '2.2.1'")
    rows: list[int] | None = Field(default=None, description="1-based data rows to read (CSV/XLSX)")


def _read_document(args: ReadDocumentArgs, ctx: Any) -> dict:
    doc = ctx.documents.get(args.source_id) or ingest.get_registered(args.source_id)
    if doc is None:
        return {"error": f"unknown source_id {args.source_id}; known: {sorted(ctx.documents)}"}
    units: list[ingest.Unit] = []
    for p in args.pages or []:
        units += doc.find_units({"page": p})
    for s in args.sections or []:
        units += [u for u in doc.units if str(u.locator.get("section", "")).startswith(s)]
    for r in args.rows or []:
        units += doc.find_units({"row": r})
    if not (args.pages or args.sections or args.rows):
        units = doc.units[:20]
    return {"document": ingest.render_for_llm(doc, units[:60])}


# ------------------------------------------------------------------ search_documents

class SearchDocumentsArgs(BaseModel):
    query: str = Field(description="Words to look for")
    k: int = Field(default=8, description="How many results")
    source_id: str | None = Field(default=None, description="Limit the search to one document")


def _search_documents(args: SearchDocumentsArgs, ctx: Any) -> dict:
    docs = [ctx.documents[args.source_id]] if args.source_id in ctx.documents else list(ctx.documents.values())
    return {"results": ingest.search(docs, args.query, max(1, min(args.k, 20)))}


# ------------------------------------------------------------------ get_table

class GetTableArgs(BaseModel):
    source_id: str = Field(description="source_id of a PDF document")
    page: int = Field(description="1-based page number")


def _get_table(args: GetTableArgs, ctx: Any) -> dict:
    doc = ctx.documents.get(args.source_id)
    if doc is None or doc.kind not in ("pdf", "specpdf"):
        return {"error": "get_table works on PDF documents given in this run"}
    return {"page": args.page, "tables": ingest.page_tables(doc, args.page)}


# ------------------------------------------------------------------ calculator

class CalculatorArgs(BaseModel):
    expression: str = Field(description="Arithmetic expression, e.g. '(1200 * 0.8) / 3'")


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv,
        ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {"min": min, "max": max, "abs": abs, "round": round, "sqrt": math.sqrt, "sum": lambda *a: sum(a)}


def safe_eval(expression: str) -> float:
    """Evaluate a plain arithmetic expression (numbers, + - * / ** % //, min/max/abs/round/sqrt)."""
    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            if isinstance(node.op, ast.Pow) and abs(ev(node.right)) > 100:
                raise ValueError("exponent too large")
            return _OPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
            return _FUNCS[node.func.id](*[ev(a) for a in node.args])
        raise ValueError(f"unsupported expression element: {ast.dump(node)[:80]}")
    return ev(ast.parse(expression.replace(",", ""), mode="eval"))


def _calculator(args: CalculatorArgs, ctx: Any) -> dict:
    return {"expression": args.expression, "value": safe_eval(args.expression)}


BUILTIN: dict[str, Tool] = {
    "read_document": Tool("read_document", "Read pages, spec paragraphs or rows of a document given in this run.",
                          ReadDocumentArgs, _read_document),
    "search_documents": Tool("search_documents", "Keyword search over the documents of this run; returns locators "
                             "and snippets.", SearchDocumentsArgs, _search_documents),
    "get_table": Tool("get_table", "Extract the tables on one PDF page as rows of cells.", GetTableArgs, _get_table),
    "calculator": Tool("calculator", "Evaluate an arithmetic expression exactly. Use it for every calculation.",
                       CalculatorArgs, _calculator),
}


def resolve_tools(names: list[str], extra: list[Tool] | None = None) -> list[Tool]:
    """Tool objects for the names in spec.yaml, plus the specialist's own tools."""
    from kaya.engine import webtools

    pool = {**BUILTIN, **webtools.get_tools(), **{t.name: t for t in (extra or [])}}
    out = [pool[n] for n in names if n in pool]
    out += [t for t in (extra or []) if t.name not in names]
    return out
