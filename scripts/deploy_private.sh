#!/usr/bin/env bash
# One-command private deployment: local open-weight model through Ollama, no internet after the model is pulled.
#
#   bash scripts/deploy_private.sh                 # check, pull, create alias, check API, smoke test, serve over MCP
#   bash scripts/deploy_private.sh --print-config  # print the MCP client JSON and exit
#   bash scripts/deploy_private.sh --no-serve      # everything except starting the server
#   bash scripts/deploy_private.sh --skip-smoke    # skip the model call in the smoke test (list tools only)
#
# Environment: KAYA_PRIVATE_BASE (model tag, default from config/Modelfile.private), KAYA_PRIVATE_ALIAS (default
# kaya-private), KAYA_HOME (where .venv lives; default: this checkout). Safe to run again: every step checks first.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
KAYA_HOME="${KAYA_HOME:-$ROOT}"
PY="$KAYA_HOME/.venv/bin/python"
ALIAS="${KAYA_PRIVATE_ALIAS:-kaya-private}"
MODELFILE="config/Modelfile.private"
BASE="${KAYA_PRIVATE_BASE:-$(sed -n 's/^FROM[[:space:]]\+//p' "$MODELFILE" | head -n1)}"

PRINT_CONFIG=0; SERVE=1; SMOKE_ARGS=()
for a in "$@"; do
  case "$a" in
    --print-config) PRINT_CONFIG=1 ;;
    --no-serve) SERVE=0 ;;
    --skip-smoke) SMOKE_ARGS+=(--list-only) ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "unknown option: $a" >&2; exit 2 ;;
  esac
done

say() { printf '[deploy_private] %s\n' "$*" >&2; }

if [ "$PRINT_CONFIG" = 1 ]; then
  cat <<JSON
{
  "mcpServers": {
    "kaya-private": {
      "command": "$PY",
      "args": ["-m", "kaya", "--profile", "private", "serve"],
      "cwd": "$ROOT",
      "env": { "KAYA_PROFILE": "private", "KAYA_HOME": "$KAYA_HOME", "KAYA_MAX_INPUT_TOKENS": "8000" }
    }
  }
}
JSON
  exit 0
fi

# 1. Python environment
[ -x "$PY" ] || { say "no virtual environment at $PY. Create it first: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"; exit 1; }
"$PY" -c "import kaya, mcp, httpx" 2>/dev/null || { say "the venv at $PY is missing packages. Run: $KAYA_HOME/.venv/bin/pip install -r requirements.txt"; exit 1; }
say "python: $("$PY" --version 2>&1)"

# 2. Ollama (installing it needs sudo, so we only tell you how)
command -v ollama >/dev/null 2>&1 || { say "Ollama is not installed. Install it with: curl -fsSL https://ollama.com/install.sh | sh"; exit 1; }
if ! curl -fsS -m 3 http://localhost:11434/api/version >/dev/null 2>&1; then
  say "Ollama is installed but not running. Start it with 'ollama serve' (or 'systemctl start ollama'), then run this script again."
  exit 1
fi
say "ollama: $(curl -fsS -m 3 http://localhost:11434/api/version)"

# 3. Model: pull if absent (the only step that needs the internet), then create the alias with num_ctx set
if ! ollama list | awk 'NR>1 {print $1}' | grep -qx "$BASE\(:latest\)\?"; then
  say "pulling $BASE (needs the internet once; about a few GB)"
  ollama pull "$BASE"
fi
if [ "$BASE" != "$(sed -n 's/^FROM[[:space:]]\+//p' "$MODELFILE" | head -n1)" ]; then
  TMP="$(mktemp)"; sed "s|^FROM .*|FROM $BASE|" "$MODELFILE" > "$TMP"; MODELFILE="$TMP"
fi
ollama create "$ALIAS" -f "$MODELFILE" >/dev/null
say "alias $ALIAS -> $BASE (num_ctx 16384)"
export KAYA_MODEL_PRIVATE_OVERRIDE="$ALIAS"

# 4. Private API check (writes config/capabilities.json profiles.private); the long-prompt test can take minutes
# The long-prompt probe (12k tokens) takes 15+ minutes on a CPU, so it is skipped when capabilities.json already records
# a passing probe for this alias; set KAYA_FORCE_LONG_CHECK=1 to run it anyway.
LONG_ARG=""
if [ "${KAYA_FORCE_LONG_CHECK:-0}" != 1 ] && "$PY" - "$ALIAS" <<'PYEOF'
import json, sys
m = json.load(open("config/capabilities.json")).get("profiles", {}).get("private", {}).get("roles", {}).get("main", {})
sys.exit(0 if m.get("model") == sys.argv[1] and m.get("checks", {}).get("long_context", {}).get("ok") else 1)
PYEOF
then LONG_ARG="--no-long-context"; say "long-prompt probe already passed for $ALIAS; skipping it"; fi
KAYA_MODEL_PRIVATE="$ALIAS" "$PY" scripts/api_check.py --profile private $LONG_ARG

# 5. Smoke test with the network guard on (an MCP call through the private profile)
"$PY" scripts/private_smoke.py "${SMOKE_ARGS[@]}"

say "private deployment is ready. MCP client config: bash scripts/deploy_private.sh --print-config"
[ "$SERVE" = 1 ] || exit 0

# 6. Serve over MCP stdio (the client starts this command itself; running it by hand is for testing)
export KAYA_PROFILE=private
export KAYA_MAX_INPUT_TOKENS="${KAYA_MAX_INPUT_TOKENS:-8000}"
exec "$PY" -m kaya --profile private serve
