"""The demo chain replays offline from demo/cache and writes a report with one card per step."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "demo" / "cache"

pytestmark = pytest.mark.skipif(not CACHE.is_dir() or not any(CACHE.rglob("*.json")), reason="demo/cache is empty")


def test_replay_writes_report():
    env = {k: v for k, v in os.environ.items() if not k.startswith(("KAYA_", "GEMINI", "NVIDIA", "OPENROUTER", "GROQ",
                                                                      "TAVILY"))}
    env["PYTHONPATH"] = str(ROOT)
    out = subprocess.run([sys.executable, "-m", "kaya", "demo", "--replay"], cwd=ROOT, env=env, capture_output=True,
                         text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]
    report = (ROOT / "demo" / "out" / "report.html").read_text()
    assert report.count('class="card ') >= 9  # one card per step
    for spec in ("spec_requirements_extractor", "vendor_prequalification", "submittal_compliance",
                 "lead_time_predictor", "expediting_tracker", "schedule_delivery_risk", "price_escalation_analyzer"):
        assert spec in report
    assert "needs_review" in report
    assert (ROOT / "demo" / "out" / "transcript.txt").is_file()
