#!/usr/bin/env bash
# Keeps the overnight Claude Code build going without a person.
#
# It watches the tmux session where Claude Code runs (default: "kaya"). Every minute it checks:
#   - A permission dialog ("Do you want to proceed?") has been open for 2 checks in a row: answer "1. Yes", and log the
#     command it approved. The team chose this on 2026-12-06 so a prompt cannot stall the build. Denied actions
#     (sudo, git push, reading .env) never show a dialog, so this cannot approve them.
#   - Claude has exited (crash, or someone quit it): start it again and paste the resume prompt.
#   - Claude is idle (its screen has not changed for 10 minutes and no project file changed either), which is what a
#     usage-limit pause or a finished turn looks like: type a short "continue" message. While the limit lasts, Claude
#     just answers with the limit message again, which costs nothing; the next try is 20 minutes later.
# It stops by itself when HANDOFF.md exists, after the deadline, or when runs/STOP_WATCHDOG exists.
#
# Usage (from the project folder, after Claude Code is running in tmux session "kaya"):
#   tmux new -d -s kaya-watch "bash scripts/keep_building.sh"   # start it in its own tmux session
#   bash scripts/keep_building.sh --check                        # print what it sees once; types nothing
#   touch runs/STOP_WATCHDOG                                     # stop it
# Log: runs/keep_building.log
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1

SESSION="${KAYA_TMUX_SESSION:-kaya}"
DEADLINE_UTC="${KAYA_WATCH_DEADLINE:-2026-12-06T15:00:00Z}"   # 20:30 IST Sunday (hand-off 14:30 UTC): people take over after this
CHECK_EVERY=60             # seconds between checks
IDLE_CHECKS=10             # unchanged checks in a row before Claude counts as idle (10 x 1 min = 10 min)
DIALOG_CHECKS=2            # checks in a row a permission dialog must be open before it is answered (about 1-2 min)
NUDGE_GAP=1200             # at least 20 minutes between two nudges
CLAUDE_CMD="claude --model opus --effort medium"
RESUME_PROMPT="Read CLAUDE.md, plan.md and STATUS.md, then continue from the next action in STATUS.md. Same rules: work autonomously and don't ask me questions."
NUDGE_PROMPT="Continue from the next action in STATUS.md. Same rules: work autonomously and don't ask me questions. (Automatic message from scripts/keep_building.sh. If you are only waiting for subagents, keep waiting; do not redo merged work.)"

mkdir -p runs
LOG="runs/keep_building.log"
log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $*" | tee -a "$LOG"; }

pane_pid()      { tmux display-message -p -t "$SESSION" '#{pane_pid}' 2>/dev/null; }
claude_running() { local p; p=$(pane_pid) || return 1; [ -n "$p" ] && pgrep -P "$p" >/dev/null 2>&1; }
screen_hash()   { tmux capture-pane -p -t "$SESSION" 2>/dev/null | md5sum | cut -d' ' -f1; }
files_changed() { # any project or worktree file changed in the last 10 minutes?
  find "$ROOT" "$ROOT"/../kaya-wp-* -path '*/.git' -prune -o -path '*/.venv' -prune -o -path '*/runs' -prune \
       -o -type f -mmin -10 -print -quit 2>/dev/null | grep -q .
}
type_line() { tmux send-keys -t "$SESSION" -l "$1" && sleep 1 && tmux send-keys -t "$SESSION" Enter; }
dialog_open() { tmux capture-pane -p -t "$SESSION" 2>/dev/null | grep -q 'Do you want to proceed'; }
yes_highlighted() { tmux capture-pane -p -t "$SESSION" 2>/dev/null | grep -qE '❯ 1\. Yes'; }
past_deadline() { [ "$(date -u +%s)" -ge "$(date -u -d "$DEADLINE_UTC" +%s)" ]; }

state() {
  if ! tmux has-session -t "$SESSION" 2>/dev/null; then echo "no tmux session '$SESSION'"; return; fi
  if claude_running; then echo "Claude running in '$SESSION'"; else echo "Claude NOT running in '$SESSION'"; fi
  if files_changed; then echo "project files changed in the last 10 min"; else echo "no project file changed in 10 min"; fi
  [ -f HANDOFF.md ] && echo "HANDOFF.md exists"
  past_deadline && echo "past deadline $DEADLINE_UTC"
  echo "last screen lines:"; tmux capture-pane -p -t "$SESSION" 2>/dev/null | grep -v '^\s*$' | tail -5
}

if [ "${1:-}" = "--check" ]; then state; exit 0; fi

log "watchdog started: session=$SESSION deadline=$DEADLINE_UTC"
last_hash=""; same=0; last_nudge=0; dialog=0
while true; do
  if [ -f HANDOFF.md ];          then log "HANDOFF.md exists: build finished, watchdog stops"; exit 0; fi
  if past_deadline;              then log "deadline $DEADLINE_UTC passed: watchdog stops"; exit 0; fi
  if [ -f runs/STOP_WATCHDOG ];  then log "runs/STOP_WATCHDOG found: watchdog stops"; rm -f runs/STOP_WATCHDOG; exit 0; fi

  if ! tmux has-session -t "$SESSION" 2>/dev/null; then
    log "tmux session '$SESSION' missing (reboot?): creating it and starting Claude"
    tmux new-session -d -s "$SESSION" -c "$ROOT"
    sleep 2
  fi

  now=$(date -u +%s)
  if ! claude_running; then
    log "Claude not running: starting it and pasting the resume prompt"
    type_line "cd '$ROOT' && $CLAUDE_CMD"
    sleep 30
    type_line "$RESUME_PROMPT"
    last_nudge=$now; same=0; last_hash=""
  elif dialog_open; then
    dialog=$((dialog+1)); same=0
    if [ "$dialog" -ge "$DIALOG_CHECKS" ] && yes_highlighted; then
      log "permission dialog open for $dialog checks: answering Yes. It asked about:"
      tmux capture-pane -p -t "$SESSION" -S -40 2>/dev/null | grep -v '^\s*$' | sed -n '/Bash command\|Read file\|Edit file\|Write file\|Fetch\|Run shell/,/Do you want to proceed/p' \
        | head -30 | sed 's/^/    | /' | tee -a "$LOG"
      tmux send-keys -t "$SESSION" Enter
      dialog=0
    fi
  else
    dialog=0
    h=$(screen_hash)
    if [ "$h" = "$last_hash" ] && ! files_changed; then same=$((same+1)); else same=0; fi
    last_hash="$h"
    if [ "$same" -ge "$IDLE_CHECKS" ] && [ $((now - last_nudge)) -ge "$NUDGE_GAP" ]; then
      log "Claude idle for $((same*CHECK_EVERY/60)) min: sending continue. Screen ended with:"
      tmux capture-pane -p -t "$SESSION" 2>/dev/null | grep -v '^\s*$' | tail -3 | sed 's/^/    | /' | tee -a "$LOG"
      type_line "$NUDGE_PROMPT"
      last_nudge=$now; same=0
    fi
  fi
  sleep "$CHECK_EVERY"
done
