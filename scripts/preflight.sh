#!/usr/bin/env bash
# Kaya preflight: run this FIRST on the build machine, before launching Claude Code.
#   bash scripts/preflight.sh            # full check, including a live LLM check (a few free-tier requests)
#   bash scripts/preflight.sh --no-api   # skip the live API check
# Exit code 0 = ready. Any [FAIL] line says exactly what to fix. Re-run until it passes.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1
NO_API=0; [ "${1:-}" = "--no-api" ] && NO_API=1
mkdir -p runs
REPORT="runs/preflight-$(date -u +%Y%m%dT%H%M%SZ).txt"
exec > >(tee "$REPORT") 2>&1

PASS=0; WARN=0; FAIL=0
ok()   { echo "  [ok]   $*"; PASS=$((PASS+1)); }
warn() { echo "  [warn] $*"; WARN=$((WARN+1)); }
fail() { echo "  [FAIL] $*"; FAIL=$((FAIL+1)); }
have() { command -v "$1" >/dev/null 2>&1; }

echo "Kaya preflight  $(date -u +%Y-%m-%dT%H:%M:%SZ)  repo=$ROOT"

echo "== Machine"
if [ -r /etc/os-release ]; then . /etc/os-release; ok "OS: ${PRETTY_NAME:-unknown} ($(uname -m))"; else warn "OS: unknown ($(uname -a))"; fi
CPUS=$(nproc 2>/dev/null || echo 1); ok "CPUs: $CPUS"
MEM_GB=$(awk '/MemTotal/ {printf "%d", $2/1024/1024}' /proc/meminfo 2>/dev/null || echo 0)
if [ "${MEM_GB:-0}" -ge 4 ]; then ok "RAM: ${MEM_GB} GB"; else warn "RAM: ${MEM_GB} GB (below 4 GB: run at most 2 agents in parallel)"; fi
FREE_GB=$(df -Pk . | awk 'NR==2 {printf "%d", $4/1024/1024}')
if [ "${FREE_GB:-0}" -ge 5 ]; then ok "Free disk: ${FREE_GB} GB"; else fail "Free disk: ${FREE_GB} GB (need >= 5 GB)"; fi
ok "Clock (UTC): $(date -u +%Y-%m-%dT%H:%M:%SZ); local TZ: $(date +%Z)"

echo "== Required tools"
PY=""
for cand in python3.12 python3.13 python3.11 python3.10 python3; do
  if have "$cand" && "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' 2>/dev/null; then PY="$cand"; break; fi
done
if [ -n "$PY" ]; then ok "Python: $($PY --version 2>&1) ($PY)"; else fail "Python >= 3.10 not found. Fix: sudo apt update && sudo apt install -y python3 python3-venv python3-pip"; fi
if [ -n "$PY" ]; then
  TMPV="$(mktemp -d)"
  if "$PY" -m venv "$TMPV/v" >/dev/null 2>&1 && [ -x "$TMPV/v/bin/pip" ]; then ok "venv + ensurepip work"
  else fail "python venv/ensurepip missing. Fix: sudo apt install -y python3-venv  (or python3.X-venv matching $($PY --version 2>&1))"; fi
  rm -rf "$TMPV"
fi
if have git; then
  GV=$(git --version | awk '{print $3}')
  if printf '%s\n2.25\n' "$GV" | sort -V -C 2>/dev/null; then fail "git $GV is too old for worktrees (need >= 2.25). Fix: sudo apt install -y git"; else ok "git $GV"; fi
else fail "git missing. Fix: sudo apt install -y git"; fi
if have curl; then ok "curl"; else fail "curl missing. Fix: sudo apt install -y curl"; fi
if have unzip || [ -n "$PY" ]; then ok "zip extraction available"; fi
if have claude; then ok "Claude Code CLI: $(claude --version 2>/dev/null | head -1)"; else warn "Claude Code CLI 'claude' not on PATH (fine if you run Claude Code from the VS Code extension)"; fi

echo "== Optional tools"
if have gh; then ok "gh (GitHub CLI) present"; else warn "gh missing: a person pushes the repo at the end (see plan.md section 3)"; fi

echo "== Private deployment (local open-weight model via Ollama)"
VRAM_GB=0
if have nvidia-smi; then
  VRAM_GB=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1 | awk '{printf "%d", $1/1024}')
  ok "GPU: $(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1), ${VRAM_GB} GB VRAM"
else ok "No NVIDIA GPU: the private model runs on the CPU"; fi
ok "CPU: $(awk -F: '/model name/ {print $2; exit}' /proc/cpuinfo | sed 's/^ *//') ($CPUS threads)"
# MemTotal of a 16 GB laptop reads as about 15 GiB, so the thresholds below are one lower than the marketing size.
if   [ "${VRAM_GB:-0}" -ge 20 ]; then PRIV="gpt-oss:20b or qwen3:30b-a3b (GPU)"
elif [ "${VRAM_GB:-0}" -ge 12 ]; then PRIV="gpt-oss:20b or qwen3:14b (GPU)"
elif [ "${VRAM_GB:-0}" -ge 8 ];  then PRIV="qwen3:8b (GPU)"
elif [ "${MEM_GB:-0}" -ge 31 ]; then PRIV="qwen3:30b-a3b (CPU, slow on long prompts) or qwen3.5:9b"
elif [ "${MEM_GB:-0}" -ge 15 ]; then PRIV="qwen3.5:9b (Q4, CPU; qwen3:8b if absent), plus qwen3:4b as the fast option"
elif [ "${MEM_GB:-0}" -ge 7 ];  then PRIV="qwen3:4b (CPU; too little RAM for 9B next to the build)"
else PRIV="none (under 8 GB RAM): private mode documented but not measured on this machine"; fi
ok "Private model for this machine: $PRIV"
if have ollama; then
  ok "ollama $(ollama --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+(\.[0-9]+)?' | head -1)"
  if curl -s --max-time 5 http://localhost:11434/api/tags >/dev/null 2>&1; then
    MODELS=$(curl -s --max-time 5 http://localhost:11434/api/tags | grep -oE '"name":"[^"]+"' | cut -d'"' -f4 | tr '\n' ' ')
    ok "Ollama server running; models pulled: ${MODELS:-none}"
    case "$MODELS" in *qwen3.5:9b*|*qwen3:8b*|*kaya-private*) ok "a 9B-class private model is pulled" ;;
      *) warn "pull the private model before launch to save time: ollama pull qwen3.5:9b && ollama pull qwen3:4b" ;; esac
  else warn "Ollama installed but not running: sudo systemctl start ollama"; fi
else
  warn "Ollama missing (needed for the private deployment, WP-P). Install: curl -fsSL https://ollama.com/install.sh | sh"
fi

echo "== Network"
probe() { # name url
  local code; code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 -A "kaya-hackathon-preflight/1.0 (research use)" "$2" 2>/dev/null)
  case "${code:-000}" in 000*) return 1 ;; esac; echo "$code"; return 0; }
for pair in "pypi|https://pypi.org/simple/openai/" "gemini-api|https://generativelanguage.googleapis.com/v1beta/models"; do
  n="${pair%%|*}"; u="${pair#*|}"
  if c=$(probe "$n" "$u"); then ok "$n reachable (HTTP $c)"; else fail "$n unreachable: $u (check proxy/firewall)"; fi
done
for pair in "UFGS specs|https://legacy.wbdg.org/dod/ufgs" "OFAC|https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.CSV" "trade.gov CSL|https://data.trade.gov/downloadable_consolidated_screening_list/v1/consolidated.csv" "BLS API|https://api.bls.gov/publicAPI/v1/timeseries/data/WPU1174" "SEC|https://www.sec.gov/search-filings/edgar-application-programming-interfaces" "data.gov|https://inventory.data.gov/" "Tavily|https://api.tavily.com/" "DuckDuckGo|https://duckduckgo.com/" "NVIDIA API|https://integrate.api.nvidia.com/v1/models" "OpenRouter|https://openrouter.ai/api/v1/models" "Groq|https://api.groq.com/openai/v1/models" "ollama.com (model downloads)|https://ollama.com/library"; do
  n="${pair%%|*}"; u="${pair#*|}"
  if c=$(probe "$n" "$u"); then ok "$n reachable (HTTP $c)"; else warn "$n unreachable: $u (the cached copy in data/raw/ is used instead, if present)"; fi
done

echo "== Repo contents"
for f in plan.md CLAUDE.md requirements.txt .env.example data/raw/specs/UFGS_DIVISION_26.zip data/raw/lists/ofac_sdn.csv data/raw/datasheets/cummins_s-6786_C600-C1000_D6E.pdf; do
  if [ -e "$f" ]; then ok "$f"; else fail "$f missing: copy the whole kaya folder, including data/raw/"; fi
done

echo "== Keys and settings"
[ -f .env ] || { cp .env.example .env 2>/dev/null && warn ".env created from .env.example: fill in GEMINI_API_KEY, NVIDIA_API_KEY and TAVILY_API_KEY"; }
envval() { local v="${!1:-}"; if [ -z "$v" ] && [ -f .env ]; then v=$(grep -E "^$1=" .env | tail -1 | cut -d= -f2- | tr -d '"'"'"' '); fi; echo "$v"; }
PROVIDER=$(envval KAYA_CLOUD_PROVIDER); PROVIDER=${PROVIDER:-gemini}
case "$PROVIDER" in
  gemini) KEYVAR=GEMINI_API_KEY ;; nvidia) KEYVAR=NVIDIA_API_KEY ;; openai) KEYVAR=OPENAI_API_KEY ;;
  anthropic) KEYVAR=ANTHROPIC_API_KEY ;; groq) KEYVAR=GROQ_API_KEY ;; openrouter) KEYVAR=OPENROUTER_API_KEY ;;
  custom) KEYVAR=KAYA_API_KEY ;; *) KEYVAR="" ;;
esac
if [ -z "$KEYVAR" ]; then fail "KAYA_CLOUD_PROVIDER=$PROVIDER is not one of gemini, nvidia, openai, anthropic, groq, openrouter, custom"; fi
DOCKEYS=0; SEEN=""
for k in $KEYVAR GEMINI_API_KEY NVIDIA_API_KEY OPENROUTER_API_KEY; do
  case " $SEEN " in *" $k "*) continue ;; esac; SEEN="$SEEN $k"
  if [ -n "$(envval $k)" ]; then ok "$k set"; DOCKEYS=$((DOCKEYS+1)); else warn "$k not set"; fi
done
if [ "$DOCKEYS" -eq 0 ]; then fail "no LLM key in .env: add GEMINI_API_KEY (https://aistudio.google.com/apikey) and NVIDIA_API_KEY (https://build.nvidia.com). Claude Code itself needs no key"
elif [ "$DOCKEYS" -eq 1 ]; then warn "only one LLM provider key: add a free backup (NVIDIA_API_KEY from https://build.nvidia.com) so an outage cannot stall the night"
else ok "$DOCKEYS LLM providers configured (automatic failover)"; fi
if [ -n "$(envval TAVILY_API_KEY)" ]; then ok "TAVILY_API_KEY set"; else warn "TAVILY_API_KEY not set (recommended, free: https://app.tavily.com); web research falls back to DuckDuckGo"; fi
for k in GROQ_API_KEY SAM_API_KEY DOL_API_KEY BLS_API_KEY; do if [ -n "$(envval $k)" ]; then ok "$k set"; else warn "$k not set (optional; that check reports 'not run')"; fi; done

echo "== Python environment"
if [ -n "$PY" ]; then
  if [ -e .venv ] && ! .venv/bin/python -c 'import sys' >/dev/null 2>&1; then rm -rf .venv; warn "removed a broken .venv (copied from another machine?)"; fi
  if [ ! -x .venv/bin/python ]; then "$PY" -m venv .venv >/dev/null 2>&1 && ok "created .venv" || fail "could not create .venv"; else ok ".venv exists"; fi
  if [ -x .venv/bin/python ]; then
    if .venv/bin/python -m pip install -q --upgrade pip >/dev/null 2>&1 && .venv/bin/python -m pip install -q -r requirements.txt; then ok "requirements installed"; else fail "pip install -r requirements.txt failed (see output above)"; fi
    if .venv/bin/python -I -c '
import importlib.metadata as m, sys
import openai, httpx, pydantic, pymupdf, pdfplumber, openpyxl, rapidfuzz, networkx, reportlab, pptx, filelock, yaml, dotenv, bs4, tavily, ddgs
from mcp.server.mcpserver import MCPServer
from mcp.client.stdio import stdio_client, StdioServerParameters
assert int(openai.__version__.split(".")[0]) >= 3, openai.__version__
print("openai", openai.__version__, "| mcp", m.version("mcp"), "| pydantic", pydantic.__version__)
'; then ok "imports OK (openai 3.x, mcp 2.x MCPServer, tavily, ddgs)"; else fail "import check failed (see traceback above)"; fi
  fi
fi

if [ "$NO_API" = "0" ] && [ -x .venv/bin/python ] && [ "$DOCKEYS" -gt 0 ]; then
  echo "== Cloud LLM providers: tests each one, builds the failover chain, writes config/capabilities.json (free-tier requests only)"
  if .venv/bin/python scripts/api_check.py; then ok "API check passed"; else fail "API check failed: see lines above and config/capabilities.json"; fi
else
  warn "live API check skipped"
fi

echo "== Summary: $PASS ok, $WARN warnings, $FAIL failures  (report: $REPORT)"
if [ "$FAIL" -gt 0 ]; then echo "NOT READY: fix every [FAIL] line, then re-run."; exit 1; fi
echo "READY: launch Claude Code in this folder (see plan.md section 3)."
