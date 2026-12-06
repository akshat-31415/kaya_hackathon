#!/usr/bin/env bash
# Fresh-clone test: clone the current HEAD to a temp dir, install into a new venv, then run `kaya list`, the offline
# tests and the MCP smoke test. Exits non-zero on the first failure. Needs network access to PyPI for the install.
set -euo pipefail

SRC="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/kaya-fresh-XXXXXX")"
trap 'rm -rf "$TMP"' EXIT
echo "== clone $(git -C "$SRC" rev-parse --short HEAD) -> $TMP/kaya"
git clone --quiet "$SRC" "$TMP/kaya"
cd "$TMP/kaya"

echo "== venv + pip install -r requirements.txt"
python3 -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt

# Keep the clone isolated from the author's keys, caches and runs.
export KAYA_HOME="$TMP/kaya" KAYA_NO_DOTENV=1 KAYA_OFFLINE=1 PYTHONPATH="$TMP/kaya"

echo "== python -m kaya list"
.venv/bin/python -m kaya list

echo "== offline pytest (excluding the MCP smoke test, run next)"
.venv/bin/python -m pytest -q -x --ignore=tests/test_mcp_smoke.py

echo "== MCP smoke test"
.venv/bin/python -m pytest -q -x tests/test_mcp_smoke.py

echo "FRESH CLONE TEST PASSED"
