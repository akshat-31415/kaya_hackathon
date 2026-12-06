"""Private deployment scripts: --print-config is valid JSON, the comparison report math, the Modelfile."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def test_print_config_is_valid_mcp_json():
    out = subprocess.run(["bash", str(ROOT / "scripts" / "deploy_private.sh"), "--print-config"],
                         capture_output=True, text=True, check=True).stdout
    cfg = json.loads(out)["mcpServers"]["kaya-private"]
    assert cfg["args"] == ["-m", "kaya", "--profile", "private", "serve"] and cfg["env"]["KAYA_PROFILE"] == "private"


def test_modelfile_sets_context():
    text = (ROOT / "config" / "Modelfile.private").read_text()
    assert "PARAMETER num_ctx 16384" in text and any(l.startswith("FROM ") for l in text.splitlines())


def _rec(cid: str, primary: float, latency: float, status: str = "ok") -> dict:
    return {"case_id": cid, "score": {"primary": primary},
            "envelope": {"status": status, "run_id": "none"},
            "common": {"schema_valid": True, "invented_entities": 0, "latency_s": latency, "model": "m", "llm_calls": 1}}


def test_report_compares_only_shared_cases(tmp_path, monkeypatch):
    import private_vs_cloud as pvc

    def fake_load(split, profile, spec_id, base=None):
        if spec_id != "spec_requirements_extractor":
            return {}
        return ({"a": _rec("a", 1.0, 5), "b": _rec("b", 0.5, 7)} if profile == "cloud"
                else {"a": _rec("a", 0.5, 100), "c": _rec("c", 1.0, 1)})

    monkeypatch.setattr(pvc, "load", fake_load)
    rep = pvc.build("dev", None, "t", None, None)
    row = next(r for r in rep["rows"] if r["specialist"] == "spec_requirements_extractor")
    assert row["case_ids"] == ["a"] and row["primary_diff"] == -0.5
    assert "spec_requirements_extractor" in pvc.render(rep)
