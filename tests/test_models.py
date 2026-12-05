"""Structure checks for the 30 specialists' models.py and spec.yaml (plan.md sections 7.3 and 9)."""
from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest
import yaml

SPEC_DIR = Path(__file__).resolve().parent.parent / "kaya" / "specialists"
EXPECTED_IDS = {
    "spec_requirements_extractor", "submittal_register_builder", "equipment_schedule_extractor",
    "procurement_log_builder", "lead_time_predictor", "vendor_discovery", "vendor_prequalification",
    "sanctions_debarment_screen", "product_equivalents_finder", "certification_check",
    "country_of_origin_check", "rfq_package_drafter", "bidder_question_responder", "addenda_ack_checker",
    "bid_leveling", "bid_exclusions_extractor", "bid_math_checker", "commercial_terms_reviewer",
    "award_memo_writer", "negotiation_brief", "submittal_compliance", "submittal_review_drafter",
    "quote_po_reconciler", "schedule_delivery_risk", "expediting_tracker", "item_record_linker",
    "delivery_document_matcher", "invoice_three_way_match", "price_escalation_analyzer",
    "supplier_risk_monitor",
}
SPEC_KEYS = {
    "id", "number", "name", "tier", "wp", "status", "version", "description", "input_model", "result_model",
    "prompt", "tools", "model_role", "effort", "max_tokens", "max_turns", "timeout_s", "confidence_threshold",
    "consumes",
}
BANNED_KEYWORDS = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "minLength", "maxLength",
                   "minItems", "maxItems", "multipleOf", "pattern"}
TOOLS = {"read_document", "search_documents", "get_table", "calculator", "web_search", "web_fetch"}


def _dirs() -> list[Path]:
    return sorted(p for p in SPEC_DIR.iterdir() if p.is_dir() and not p.name.startswith("__"))


def _load_spec(d: Path) -> dict:
    return yaml.safe_load((d / "spec.yaml").read_text())


def _walk(node, found: set[str]) -> None:
    if isinstance(node, dict):
        for k, v in node.items():
            if k in BANNED_KEYWORDS and not isinstance(v, dict):
                found.add(k)
            _walk(v, found)
    elif isinstance(node, list):
        for v in node:
            _walk(v, found)


def _refs(node) -> set[str]:
    out: set[str] = set()
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "$ref":
                out.add(v.rsplit("/", 1)[-1])
            else:
                out |= _refs(v)
    elif isinstance(node, list):
        for v in node:
            out |= _refs(v)
    return out


def _has_cycle(schema: dict) -> bool:
    defs = schema.get("$defs", {})
    graph = {name: _refs(body) for name, body in defs.items()}
    state: dict[str, int] = {}

    def visit(n: str) -> bool:
        if state.get(n) == 1:
            return True
        if state.get(n) == 2:
            return False
        state[n] = 1
        if any(visit(m) for m in graph.get(n, ()) if m in graph):
            return True
        state[n] = 2
        return False

    return any(visit(n) for n in graph)


def test_ids_are_the_thirty() -> None:
    assert {d.name for d in _dirs()} == EXPECTED_IDS
    assert len(EXPECTED_IDS) == 30


@pytest.mark.parametrize("d", _dirs(), ids=lambda d: d.name)
def test_spec_yaml(d: Path) -> None:
    spec = _load_spec(d)
    assert set(spec) >= SPEC_KEYS
    assert spec["id"] == d.name
    assert spec["status"] in {"active", "beta"}
    assert spec["tier"] in {1, 2, 3}
    assert spec["model_role"] in {"main", "light"}
    assert spec["effort"] == {1: "high", 2: "medium", 3: "low"}[spec["tier"]]
    assert set(spec["tools"]) <= TOOLS
    assert set(spec["consumes"]) <= EXPECTED_IDS
    assert re.match(r"^\d+\.\d+\.\d+$", spec["version"])
    assert len(spec["description"].strip()) > 80
    for key in ("input_model", "result_model"):
        mod, _, cls = spec[key].partition(":")
        assert mod == f"kaya.specialists.{d.name}.models" and cls in {"Input", "Result"}
        assert hasattr(importlib.import_module(mod), cls)
    assert spec["prompt"] == "prompt.md"


def test_numbers_unique_and_match_catalogue() -> None:
    nums = sorted(_load_spec(d)["number"] for d in _dirs())
    assert nums == list(range(1, 31))


@pytest.mark.parametrize("d", _dirs(), ids=lambda d: d.name)
def test_models_schema(d: Path) -> None:
    mod = importlib.import_module(f"kaya.specialists.{d.name}.models")
    for name in ("Input", "Result"):
        schema = getattr(mod, name).model_json_schema()
        assert not _has_cycle(schema), f"{d.name}.{name} is recursive"
        bad: set[str] = set()
        _walk(schema, bad)
        assert not bad, f"{d.name}.{name} has constraints {bad}"
        assert schema.get("description"), f"{d.name}.{name} needs a description"


@pytest.mark.parametrize("d", _dirs(), ids=lambda d: d.name)
def test_every_field_described(d: Path) -> None:
    mod = importlib.import_module(f"kaya.specialists.{d.name}.models")
    for name in ("Input", "Result"):
        schema = getattr(mod, name).model_json_schema()
        for cls_name, body in [(name, schema), *schema.get("$defs", {}).items()]:
            for field, prop in body.get("properties", {}).items():
                assert "description" in prop or "$ref" in prop or "allOf" in prop, f"{cls_name}.{field}"


def test_empty_result_validates_where_defaults_exist() -> None:
    from kaya.specialists.spec_requirements_extractor.models import Result

    assert Result().requirements == []


def test_item_key_helper() -> None:
    from kaya.schemas import make_item_key

    assert make_item_key("Gen Set", "2000 kW", "abc") == make_item_key("gen set", "2000-kW", "abc")
