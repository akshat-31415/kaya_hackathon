"""Test setup: offline, isolated state, and a FakeLLM serving tests/fixtures/llm/ (plan.md section 14, row 36).

Every test runs with KAYA_OFFLINE=1, its own temporary runs/ and .cache/ (never $KAYA_HOME/.cache), no .env, and a
FakeLLM installed, so no test can reach a real model. Use the `fake_llm` fixture to add rules in code:

    def test_x(fake_llm):
        fake_llm.add({"parsed": {...}}, specialist="my_id", result_model="FinalAnswer")
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="kaya-tests-"))
os.environ.update({
    "KAYA_OFFLINE": "1",
    "KAYA_NO_DOTENV": "1",
    "KAYA_PROFILE": "cloud",
    "KAYA_RUNS_DIR": str(_TMP / "runs"),
    "KAYA_CACHE_DIR": str(_TMP / "cache"),
    "KAYA_LEDGER_TAG": "tests",
})
for _var in ("KAYA_TAG_MAX_REQUESTS", "KAYA_FORCE_ROLE", "KAYA_FAKE_LLM", "KAYA_INCLUDE_BETA", "TAVILY_API_KEY"):
    os.environ.pop(_var, None)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
LLM_FIXTURES = FIXTURES / "llm"
MINI_SPEC = FIXTURES / "docs" / "mini_spec.SEC"


@pytest.fixture(autouse=True)
def fake_llm():
    """A FakeLLM with every recorded fixture, installed for the duration of each test."""
    from kaya.engine import llm
    from kaya.engine.fake import FakeLLM

    fake = FakeLLM(LLM_FIXTURES)
    llm.set_fake(fake)
    yield fake
    llm.set_fake(None)


@pytest.fixture
def state_dir(tmp_path, monkeypatch):
    """Fresh runs/ and .cache/ folders for one test."""
    monkeypatch.setenv("KAYA_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("KAYA_CACHE_DIR", str(tmp_path / "cache"))
    return tmp_path
