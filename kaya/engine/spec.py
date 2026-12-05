"""spec.yaml model (plan.md section 7.3) and loading of a specialist's models, prompt, hooks and tools."""
from __future__ import annotations

import importlib
from functools import cached_property
from pathlib import Path
from types import ModuleType
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

SPECIALISTS_DIR = Path(__file__).resolve().parents[1] / "specialists"
BASE_PROMPT = Path(__file__).resolve().parent / "base_prompt.md"


class SpecConfig(BaseModel):
    """One specialist's spec.yaml."""

    model_config = ConfigDict(extra="allow", ignored_types=(cached_property,))

    id: str
    number: int
    name: str
    tier: int
    wp: str = ""
    status: Literal["active", "beta"] = "beta"
    version: str = "0.1.0"
    description: str
    input_model: str
    result_model: str
    prompt: str = "prompt.md"
    tools: list[str] = []
    model_role: Literal["main", "light"] = "main"
    effort: Literal["low", "medium", "high"] | None = "medium"
    max_tokens: int = 16000
    max_turns: int = 8
    timeout_s: int = 420
    confidence_threshold: float = 0.7
    consumes: list[str] = []

    @property
    def folder(self) -> Path:
        """kaya/specialists/<id>/."""
        return SPECIALISTS_DIR / self.id

    @cached_property
    def Input(self) -> type[BaseModel]:  # noqa: N802 - mirrors the model name
        """The specialist's Input model class."""
        return _load_attr(self.input_model)

    @cached_property
    def Result(self) -> type[BaseModel]:  # noqa: N802
        """The specialist's Result model class."""
        return _load_attr(self.result_model)

    def prompt_text(self) -> str:
        """Base prompt (shared rules) followed by the specialist's prompt.md (empty if missing)."""
        base = BASE_PROMPT.read_text() if BASE_PROMPT.is_file() else ""
        p = self.folder / self.prompt
        own = p.read_text() if p.is_file() else ""
        return (base.strip() + "\n\n" + own.strip()).strip()

    def hooks(self) -> ModuleType | None:
        """kaya.specialists.<id>.hooks, if the file exists."""
        return _optional_module(f"kaya.specialists.{self.id}.hooks", self.folder / "hooks.py")

    def extra_tools(self) -> list:
        """TOOLS list from kaya.specialists.<id>.tools, if the file exists."""
        mod = _optional_module(f"kaya.specialists.{self.id}.tools", self.folder / "tools.py")
        return list(getattr(mod, "TOOLS", [])) if mod else []


def _load_attr(path: str):
    mod_name, _, attr = path.partition(":")
    return getattr(importlib.import_module(mod_name), attr)


def _optional_module(name: str, file: Path) -> ModuleType | None:
    if not file.is_file():
        return None
    return importlib.import_module(name)


def load_spec(spec_id: str) -> SpecConfig:
    """Load kaya/specialists/<spec_id>/spec.yaml."""
    path = SPECIALISTS_DIR / spec_id / "spec.yaml"
    if not path.is_file():
        raise KeyError(f"unknown specialist: {spec_id}")
    return SpecConfig(**yaml.safe_load(path.read_text()))
