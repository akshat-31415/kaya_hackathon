"""Fill the final numbers into README.md and HANDOFF.draft.md (orchestrator helper, P4).

Runs scripts/private_vs_cloud.py on the held-out split, copies its Markdown report between the PRIVATE markers of
README.md and HANDOFF.draft.md, writes the `python -m kaya quota` output between the QUOTA markers, and rebuilds the
deck. Idempotent.

    python scripts/finalize_docs.py
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def _run(*args: str) -> str:
    return subprocess.run([PY, *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def _fill(path: Path, tag: str, body: str) -> None:
    text = path.read_text()
    pat = re.compile(rf"(<!-- {tag} -->\n).*?(\n<!-- /{tag} -->)", re.S)
    if not pat.search(text):
        raise SystemExit(f"{path.name}: markers <!-- {tag} --> not found")
    path.write_text(pat.sub(lambda m: m.group(1) + body.strip() + m.group(2), text))


def main() -> int:
    _run("scripts/private_vs_cloud.py", "--split", "heldout", "--tier", "1", "--label", "held-out")
    report = (ROOT / "evals" / "results" / "private_vs_cloud.md").read_text()
    report = re.sub(r"(?m)^# .*\n", "", report, count=1)  # drop the report's own title
    _fill(ROOT / "README.md", "PRIVATE_RESULTS", report)
    handoff = ROOT / "HANDOFF.draft.md"
    if not handoff.exists():
        handoff = ROOT / "HANDOFF.md"
    _fill(handoff, "PRIVATE", report)
    quota = _run("-m", "kaya", "quota")
    _fill(handoff, "QUOTA", "```\n" + quota.strip() + "\n```")
    _run("deck/build_deck.py")
    print("README, HANDOFF and deck updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
