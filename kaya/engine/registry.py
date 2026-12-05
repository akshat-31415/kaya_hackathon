"""Specialist registry: scans kaya/specialists/*/spec.yaml (no central list, so no merge conflicts)."""
from __future__ import annotations

import sys

from kaya.engine import config
from kaya.engine.spec import SPECIALISTS_DIR, SpecConfig, load_spec


def all_specs() -> list[SpecConfig]:
    """Every specialist with a valid spec.yaml, sorted by number. Broken specs are reported on stderr and skipped."""
    out = []
    for path in sorted(SPECIALISTS_DIR.glob("*/spec.yaml")):
        try:
            out.append(load_spec(path.parent.name))
        except Exception as e:  # one broken spec must not take the server down
            print(f"[kaya.registry] skipping {path.parent.name}: {type(e).__name__}: {e}", file=sys.stderr)
    return sorted(out, key=lambda s: s.number)


def include_beta() -> bool:
    """KAYA_INCLUDE_BETA=1 also exposes beta specialists."""
    return config.env_flag("KAYA_INCLUDE_BETA")


def active_specs(with_beta: bool | None = None) -> list[SpecConfig]:
    """Specialists exposed as tools: status active, plus beta when KAYA_INCLUDE_BETA=1."""
    beta = include_beta() if with_beta is None else with_beta
    return [s for s in all_specs() if s.status == "active" or beta]


def get_spec(spec_id: str) -> SpecConfig:
    """One specialist's spec (any status)."""
    return load_spec(spec_id)


def describe(spec: SpecConfig) -> dict:
    """Summary for list_specialists: id, number, name, tier, status, description, input JSON schema."""
    try:
        schema = spec.Input.model_json_schema()
    except Exception as e:
        schema = {"error": f"{type(e).__name__}: {e}"}
    return {"id": spec.id, "number": spec.number, "name": spec.name, "tier": spec.tier, "status": spec.status,
            "version": spec.version, "description": " ".join(spec.description.split()), "consumes": spec.consumes,
            "input_schema": schema}
