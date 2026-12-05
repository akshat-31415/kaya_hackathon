# Build laptop setup (about 20 minutes of your time)

You set up this Ubuntu laptop and start Claude Code. Claude then builds the whole project on its own overnight,
following `plan.md`, until about **Sunday 18:00 IST**. Come back then for the last section of this file.

**You need:**
- the laptop on mains power, with stable Wi-Fi;
- the team's Claude Pro login;
- a Google account;
- about 15 GB of free disk space.

## 1. Tools and the project folder (3 min)
```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip git curl unzip tmux
claude --version || curl -fsSL https://claude.ai/install.sh | bash   # installs Claude Code if it is missing
```
Get the project from GitHub (accept the repo invite first if it's private):
```bash
git clone <repo-url> ~/kaya && cd ~/kaya && git log --oneline   # you should see the setup commits
```
If git asks for a password, use a GitHub personal access token (github.com → Settings → Developer settings →
Personal access tokens). If you can't use GitHub, copy the folder instead, including the hidden `.git` folder but not
`.venv`.

## 2. Free API keys (7 min)
1. **Gemini** (main model): open https://aistudio.google.com/apikey, sign in, click **Create API key** and copy it.
   Do **not** set up billing.
2. **NVIDIA** (automatic backup when Gemini is overloaded or down): sign in at https://build.nvidia.com, create an
   API key (it starts with `nvapi-`) and copy it.
3. **Tavily** (web search): sign up at https://app.tavily.com and copy the key from the dashboard.
4. Put the keys in `.env`:
   ```bash
   cp -n .env.example .env
   nano .env   # fill in GEMINI_API_KEY=, NVIDIA_API_KEY=, TAVILY_API_KEY=, then save (Ctrl+O, Enter) and exit (Ctrl+X)
   ```
   Leave every other line as it is.

Use **one key per service**, from one account. Making keys on several Google accounts to multiply the free limit is
against Google's terms and can get the accounts suspended in the middle of the night.

Optional, for the team to decide: a one-time **$10 OpenRouter credit** (https://openrouter.ai) adds a third provider
with 1,000 free-model requests a day. It's prepaid, so it can never charge more. If you buy it, add
`OPENROUTER_API_KEY=` and `KAYA_RPD_OPENROUTER=1000` to `.env`.

## 3. Local AI model for the offline mode (2 min, then about 9 GB downloads in the background)
```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3.5:9b || ollama pull qwen3:8b
ollama pull qwen3:4b
```
Do step 4 in a second terminal while this downloads.

## 4. Check everything (5 min)
```bash
cd ~/kaya && bash scripts/preflight.sh
```
Run it until the last line says **READY**. Each `[FAIL]` line says how to fix it; `[warn]` lines are fine. It makes a
few free requests to each provider, picks the models and sets up the automatic failover. If Gemini happens to be
overloaded right then, it says so and starts on NVIDIA; that's fine.

## 5. Keep the laptop awake (1 min)
```bash
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
```
Keep it plugged in with the lid open. Avoid heavy use until Sunday: the build needs the CPU and memory.

## 6. Let Claude work without asking (1 min)
```bash
mkdir -p .claude && cp scripts/claude-settings.json .claude/settings.json
```
This lets Claude Code run shell commands in this project without asking, except `sudo` and `git push`, and stops it
from reading `.env`. An unattended overnight run needs this. If you'd rather not allow that on your personal
account, create a separate Ubuntu user for the build and do every step there.

## 7. Start the build (2 min)
```bash
tmux new -s kaya
cd ~/kaya && claude --model opus --effort medium
```
If asked, log in with the team's Claude Pro account. Then paste this prompt:

> Read CLAUDE.md and plan.md in full, then execute plan.md starting at phase P0. Work autonomously until HANDOFF.md
> is written. Do not ask me questions: when blocked, follow plan.md sections 14 and 15 and record the decision in
> STATUS.md. Keep STATUS.md current at every gate.

Wait about 10–15 minutes, until `STATUS.md` appears and Claude is clearly working. Then press **Ctrl+B**, then **D**,
to detach, and start the restart watchdog in its own tmux session:
```bash
tmux new -d -s kaya-watch "bash scripts/keep_building.sh"
```
Every 5 minutes it checks the `kaya` session. If Claude has exited, it starts it again with the resume prompt below.
If Claude has been idle for 10 minutes (a usage-limit pause looks like this), it types a "continue" message, at most
every 20 minutes. It stops by itself once `HANDOFF.md` exists or at 19:00 IST Sunday. Log: `runs/keep_building.log`.
Check it with `bash scripts/keep_building.sh --check`; stop it with `touch runs/STOP_WATCHDOG`.

Start tmux from a normal terminal window, not VS Code's built-in terminal: tmux keeps the environment of the
terminal that first started it, and VS Code's (a snap) breaks the shell inside tmux. You can close the terminal; the build keeps running. Don't use the same Claude account anywhere else until
Sunday, because usage limits are shared.

## While it runs (optional)
- To watch: `tmux attach -t kaya` (detach again with Ctrl+B, D), or `cat ~/kaya/STATUS.md`.
- **If Claude has stopped** (a usage-limit message, a crash or a reboot):
  1. Wait for the reset time if one is shown.
  2. Run `tmux attach -t kaya` (or `tmux new -s kaya` after a reboot).
  3. Run `claude --model opus --effort medium` and paste:
     > Read CLAUDE.md, plan.md and STATUS.md, then continue from the next action in STATUS.md. Same rules: work
     > autonomously and don't ask me questions.
- Don't edit files in the folder while the build runs.

## Sunday from 18:00 IST: finish and submit (about 2 hours)
1. Read what was built: `cat ~/kaya/HANDOFF.md`.
2. Push the results to the same GitHub repo: `cd ~/kaya && git push origin main --tags` (use your personal access
   token if asked for a password). Before submitting, make the repo public or give the judges access.
3. Record the video (5 minutes or less) following `demo/VIDEO_SCRIPT.md`. Switch Wi-Fi off for the offline-mode
   part.
4. Open `deck/deck.pptx` and add team names, affiliations and division on slide 1. Check the laptop's hardware line
   on the private-deployment slide.
5. Submit the form: repo link, video, deck, track "Track 03: Vertical Agents", division and team details.
6. Let the laptop sleep again:
   `sudo systemctl unmask sleep.target suspend.target hibernate.target hybrid-sleep.target`.
