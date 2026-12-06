"""Rebuild every WP-HO1 case deterministically (run from the repo root with the venv python)."""
import subprocess, sys
from pathlib import Path
H = Path(__file__).parent
for b in ["b5", "b6", "b7", "b9", "b15", "b21", "b24", "b25", "b26", "b29"]:
    r = subprocess.run([sys.executable, str(H / f"{b}.py")], capture_output=True, text=True)
    print(b, "rc", r.returncode, (r.stderr or "")[-300:])
