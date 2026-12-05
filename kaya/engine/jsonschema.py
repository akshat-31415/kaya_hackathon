"""JSON-schema helpers: flatten Pydantic schemas for providers that reject $ref, anyOf and additionalProperties."""
from __future__ import annotations

import copy
import re
from typing import Any

from pydantic import BaseModel

_KEEP = {"type", "properties", "required", "items", "enum", "description"}


def flatten(schema_or_model: dict | type[BaseModel]) -> dict:
    """Inline $ref, drop null branches of anyOf (the field becomes non-required), keep only portable keywords.

    Kept keywords: type, properties, required, items, enum, description (plan.md section 5). Free-form dicts become
    `{"type": "object"}`. The original model still validates the arguments, so nothing is lost.
    """
    schema = schema_or_model.model_json_schema() if isinstance(schema_or_model, type) else copy.deepcopy(schema_or_model)
    defs = schema.get("$defs", {}) or schema.get("definitions", {})
    return _walk(schema, defs, depth=0)


def _walk(node: Any, defs: dict, depth: int) -> Any:
    if depth > 12 or not isinstance(node, dict):
        return node
    if "$ref" in node:
        name = node["$ref"].split("/")[-1]
        merged = {**defs.get(name, {}), **{k: v for k, v in node.items() if k != "$ref"}}
        return _walk(merged, defs, depth + 1)
    for key in ("anyOf", "oneOf"):
        if key in node:
            branches = [b for b in node[key] if not (isinstance(b, dict) and b.get("type") == "null")]
            base = _walk(branches[0], defs, depth + 1) if branches else {"type": "string"}
            if node.get("description") and isinstance(base, dict):
                base = {**base, "description": node["description"]}
            return base
    if "allOf" in node and len(node["allOf"]) == 1:
        merged = {**node["allOf"][0], **{k: v for k, v in node.items() if k != "allOf"}}
        return _walk(merged, defs, depth + 1)
    if "const" in node and "enum" not in node:
        node = {**node, "enum": [node["const"]]}
    out: dict = {}
    for k, v in node.items():
        if k not in _KEEP:
            continue
        if k == "properties":
            out[k] = {pk: _walk(pv, defs, depth + 1) for pk, pv in v.items()}
        elif k == "items":
            out[k] = _walk(v, defs, depth + 1)
        else:
            out[k] = v
    if node.get("type") == "object" or "properties" in out:
        out["type"] = "object"
        props = out.get("properties", {})
        required = [r for r in node.get("required", []) if r in props and not _was_optional(node, r)]
        if required:
            out["required"] = required
        else:
            out.pop("required", None)
    if out.get("type") == "array" and "items" not in out:
        out["items"] = {"type": "string"}
    if not out.get("type") and "enum" not in out:
        out["type"] = "string"
    return out


def _was_optional(node: dict, name: str) -> bool:
    prop = node.get("properties", {}).get(name, {})
    branches = prop.get("anyOf") or prop.get("oneOf") or []
    return any(isinstance(b, dict) and b.get("type") == "null" for b in branches)


def strip_json(text: str) -> str:
    """Pull one JSON object out of model text: drop <think> blocks and code fences, keep the outer braces."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.S)
    if m:
        text = m.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if start != -1 and end > start else text
