# Demo video script (4:30, limit is 5:00)

Commands run from the repo root with the venv Python (`.venv/bin/python`). Numbers on screen come from files in the repo
(`evals/results/scoreboard.md`, `demo/out/transcript.txt`). Say only what is on screen. Total: 0:20 + 0:35 + 1:20 +
0:35 + 0:40 + 0:40 + 0:20 = 4:30.

## Before recording (not on camera)
1. Cloud keys are in `.env` (do not show the file). Close other heavy programs: the private segment needs RAM.
2. **Pre-warm the local model**, because the first call after a cold start loads the model into memory and takes minutes:
   `ollama run kaya-private-fast "ok" --keepalive 30m` (or send one request to the alias the deploy script created and
   check `ollama ps` shows it loaded). Do this about 10 minutes before the private segment. The deploy script's smoke test is
   skipped in the video (`--skip-smoke`) for the same reason.
3. `.venv/bin/python -m kaya demo --replay` once, so `demo/out/report.html` exists. Open the report in a browser tab.
4. Open `evals/results/scoreboard.md` in a viewer and an MCP client (Claude Desktop or Claude Code) configured as in
   `docs/MCP_SETUP.md`. Terminal font large (at least 18 pt).
5. Record the private segment last, separately, with networking off, and cut it in.

## 0:00 to 0:20  Intro
Screen: the title slide (`deck/deck.pptx` slide 1), then the repo folder in a terminal.
> "Procurement teams lose days comparing bids, chasing late equipment and checking submittals by hand. Kaya is 26
> procurement specialists that another agent, like Amber, can call over MCP. Each one returns structured output, cites
> its sources, gives a confidence score, and hands the decision to a person when it is not sure."

## 0:20 to 0:55  The tools, over MCP
Command: `.venv/bin/python -m kaya list`
Screen: the list of 26 specialists with tier and status. Then the MCP client showing the same tools under the `kaya`
server (ask it to list the Kaya tools).
> "One command lists the specialists. The same list shows up as MCP tools in any client. Tier 1 are the seven the brief
> names plus three we added. Four more are written but marked beta and not shipped."

## 0:55 to 2:15  The demo chain
Command: `.venv/bin/python -m kaya demo --replay` (runs offline from cache in seconds; say so).
Screen: the terminal output step by step (it matches `demo/out/transcript.txt`): requirements extracted from a UFGS spec,
vendors found on the web, a vendor pre-qualified, three bids leveled, a data sheet checked against the spec, lead times,
supplier emails, schedule risk, a price escalation claim.
> "Ten steps, each specialist feeding the next: the spec requirements go into compliance checking, discovered vendors go
> into pre-qualification, and the bids are leveled to a common scope. This replay uses cached model answers, so it runs
> with no key and no internet."

Then open `demo/out/report.html` in the browser. Scroll to the bid leveling card, expand its citations, and click a source
link on the vendor discovery card.
> "Every finding has citations: a verbatim quote and where it came from, a document and a row or page, or a URL. A
> grounding validator checks that each quote really appears at that location. The model never marks its own work as
> verified."

## 2:15 to 2:50  One needs_review, explained
Screen: report.html, step `#7a vendor_prequalification` (status needs_review, confidence 0.60), then the "needs a person" line.
> "This one stops on purpose. We asked it to pre-qualify a fictional vendor. Sanctions and debarment lists were screened
> and passed, but the safety, licence, financial and news checks could not run, because a data file or key was missing.
> It does not guess and it does not count a check that did not run as a pass. It returns needs_review with a specific
> question for a person: which of the four checks should be completed by hand."

## 2:50 to 3:25  Held-out scoreboard
Screen: `evals/results/scoreboard.md` (heldout rows) or deck slide 7.
> "These are held-out cases, built by separate agents from different templates than the ones we developed on, scored in
> a single run, with no tuning afterwards. Across all 26 specialists, every output was schema-valid, citations that were
> present were verified, and invented entities were zero except one specialist with three, which we report. The
> trap cases are handled in 34 of 38. Four of the ten Tier 1 specialists met their targets. Bid leveling, spec
> extraction, vendor discovery and submittal compliance are weak, and the scoreboard says so. When they are unsure
> they go to needs_review instead of inventing."

(Check the figures against `evals/results/scoreboard.json` before recording; if the held-out run is repeated, update them.)

## 3:25 to 4:05  Private mode, 40 seconds (recorded with networking off)
Setup: show the network indicator off, or run `nmcli networking off` (restore with `nmcli networking on`). Ollama and the
model are already on the machine and pre-warmed.
Commands:
1. `bash scripts/deploy_private.sh --no-serve --skip-smoke`
   (checks Ollama, finds the model and alias already present, runs the private API check; no download is needed.)
2. `.venv/bin/python -m kaya --profile private run lead_time_predictor --input <case.json from evals/dev/lead_time_predictor/>`
   `lead_time_predictor` is a Python-only specialist, so it answers fast on a CPU-only laptop; the LLM-based Tier 1 specialists
   take minutes per case there (see `docs/PRIVATE_DEPLOYMENT.md`). Swap `price_escalation_analyzer` if its input is handier.
3. `cat runs/private_violations.jsonl` (empty or missing: zero network violations).
> "Networking is off. One command brings up the private profile on an open-weight model served locally by Ollama. This is a
> CPU-only laptop, no GPU. Here is a Tier 1 specialist answering with sources, and the network guard log, which stays
> empty: any connection to a non-local address would be refused and recorded. On this hardware the model-based
> specialists take minutes per case, and a GPU server runs the same script with a larger model."

## 4:05 to 4:30  Close
Screen: deck slide 10 (method and roadmap), then the repo README.
> "Everything here was built on free tiers, from public sources and synthetic documents, with a split between development
> and held-out cases. Kaya is the set of specialists Amber can call without a person re-checking every answer, and with a
> person in the loop exactly where the evidence runs out. Next: bigger local models on a GPU server, more real data, and
> closer integration with Amber."

## Timing notes
- If the demo replay output is long, speed up the video during scrolling; keep narration steady.
- If the private model is slow, cut the recording at the answer (show timestamps on the terminal clock).
- Do not show `.env`, API keys or personal details.
