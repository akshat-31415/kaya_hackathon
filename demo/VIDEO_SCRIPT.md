# Demo video script (4:45; the limit is 5:00)

**Who uses this:** the person recording and the narrator. **Who watches:** the Kaya judges. They score accuracy (40%),
customer value (30%), trustworthiness (20%) and build quality (10%); the brief asks for "the agent solving a realistic
example from start to finish", for the models to be named "with a rough cost and response time per run", and says
winners "go deeper than an API call". Every segment below answers one of those.

Rules for the recording:
- Say only what is on screen or in the repo. Every number comes from `demo/out/transcript.txt`,
  `evals/results/scoreboard.md`, `evals/results/private_vs_cloud.md`, `HANDOFF.md` or deck slide 9 (checked 2026-12-06).
- Narration is about 140 words a minute; each segment's lines fit its time. Do not add lines; cut screen time instead.
- Never show `.env`, API keys or personal details. Terminal font at least 18 pt. Mark any speed-up "sped up" on screen.

| # | Segment | Time | Length | Judged on |
| --- | --- | --- | --- | --- |
| 1 | The problem | 0:00-0:15 | 15 s | customer value |
| 2 | One suite, callable by Amber | 0:15-0:35 | 20 s | every-entry rules (MCP, structured, shared formats) |
| 3 | One project, start to finish | 0:35-1:55 | 80 s | customer value, accuracy |
| 4 | When it is not sure | 1:55-2:30 | 35 s | trustworthiness |
| 5 | Deeper than an API call | 2:30-2:50 | 20 s | "go deeper" |
| 6 | Held-out accuracy | 2:50-3:25 | 35 s | accuracy |
| 7 | Private mode, offline | 3:25-4:15 | 50 s | the private-deployment specialist |
| 8 | Models, cost, speed, close | 4:15-4:45 | 30 s | build quality, required model/cost/time statement |

---

## Before recording (not on camera, about 20 minutes)

1. Close Chrome, WhatsApp and other heavy apps: the local model needs about 7 GB of RAM.
2. Build the demo report: `.venv/bin/python -m kaya demo --replay`. Open `demo/out/report.html` in a browser tab.
3. Open `deck/deck.pptx` (slides 1, 2, 7, 8, 9, 10) and `docs/MCP_SETUP.md` (the `mcpServers` block) ready to switch to.
4. **Live step for segment 3:** run it once off camera to know its length (about half a minute on the cloud model):
   `.venv/bin/python -m kaya run schedule_delivery_risk --input evals/dev/schedule_delivery_risk/sd_dev_001/case.json`
   If the cloud provider is slow or down when you record, skip the live step and keep the replay line.
5. **Pre-warm the local model** about 10 minutes before segment 7: `ollama run kaya-private-fast "ok" --keepalive 30m`,
   then `ollama ps` should list it.
6. Record segment 7 **separately with networking off**, and cut it in. Record the rest in one or two takes.

---

## 1. The problem (0:00-0:15)

**Screen:** deck slide 1, then slide 2.

> "On a construction project, schedules slip in procurement: a late generator, a submittal that misses the spec, a bid
> that looks cheapest until the scope is leveled. Kaya does that checking, and shows its evidence."

## 2. One suite, callable by Amber (0:15-0:35)

**Screen:** terminal, `.venv/bin/python -m kaya list`. Then 5 seconds on the `mcpServers` block in `docs/MCP_SETUP.md`.

> "Kaya is 26 procurement specialists, including all seven the brief names, served as one MCP server that Amber can call.
> They share one data format, so one specialist's output feeds the next. Three lines of config connect it to any MCP
> client."

## 3. One project, start to finish (0:35-1:55)

**Screen:** terminal, `.venv/bin/python -m kaya demo --replay`; let the ten steps scroll (speed up the scroll, not the
voice). Then `demo/out/report.html`: the cards for #1, #15, #5, #24 and #29. Then the live step from the preparation
list, sped up, showing its answer.

> "Here is one electrical package for a data centre, from spec to price claim. The spec is a real public one, UFGS
> 26 33 53; the bids, data sheets, emails and purchase orders are synthetic.
>
> The spec extractor pulls 122 UPS requirements, and those feed the compliance check of the UPS data sheet. Vendor
> discovery finds switchgear suppliers on the web, and pre-qualification screens them against sanctions and debarment
> lists. Bid leveling puts three bids on a common scope and recommends the lowest leveled total, with 27 citations.
>
> Lead times come as ranges, not guesses: this generator is 43 to 120 weeks, about 80 at the median. Schedule risk finds a
> generator arriving 23 days late, which pushes energization by 23 days. And a supplier's 6 percent escalation claim:
> Kaya finds about 3.4 percent justified by the index.
>
> That replay used cached answers, so it runs with no key. Here is one step running live on the cloud model."

## 4. When it is not sure (1:55-2:30)

**Screen:** report.html. Open the bid leveling card's citations and click one to show the quote and its location. Then
step **#7a vendor_prequalification** (needs_review, confidence 0.60) and its "needs a person" line, then step
**#21 submittal_compliance** (needs_review, confidence 0.81, below 0.85).

> "Every finding carries a verbatim quote and its location. A validator checks the quote is really there; the model
> never marks its own work verified.
>
> When the evidence runs out, it stops. This vendor passed the sanctions screens, but four checks couldn't run, so it
> won't call that a pass; it asks a person which to finish. Here, confidence is below a calibrated threshold, so it goes
> to review instead of guessing."

## 5. Deeper than an API call (2:30-2:50)

**Screen:** deck slide 4 (architecture), or slide 3 (the suite).

> "Under the hood: Python does every calculation, the model only reads and judges. Scanned pages are read with OCR. An
> item linker matches the same equipment across specs, bids, purchase orders, deliveries and invoices. And every step of every run is
> logged."

## 6. Held-out accuracy (2:50-3:25)

**Screen:** deck slide 7, or the held-out rows of `evals/results/scoreboard.md`.

> "We tested on 166 held-out cases, built separately from our development cases, scored once, with no tuning after.
> Thirteen specialists scored 0.9 or higher. Every output was valid, every citation present was verified, and 34 of 38
> trap cases were caught. Twenty-five of 26 specialists invented nothing. Bid leveling, vendor discovery and submittal
> compliance are below target, and the scoreboard says so plainly."

## 7. Private mode, offline (3:25-4:15), recorded with networking off

**Setup:** show the network icon off, or run `nmcli networking off` (afterwards: `nmcli networking on`). The local model
is pre-warmed.

**Screen and commands:**
1. `bash scripts/deploy_private.sh --no-serve --skip-smoke` (checks Ollama and the model; downloads nothing).
2. `.venv/bin/python -m kaya --profile private run price_escalation_analyzer --input evals/dev/price_escalation_analyzer/pe_dev_001/case.json`
   One to three minutes on this laptop: keep the terminal clock visible, cut the wait, show the answer and its citations.
3. `cat runs/private_violations.jsonl` (empty or "No such file": zero network violations).
4. Deck slide 8 for the comparison.

> "Networking is off. One command brings up the private profile: an open-weight model, Qwen3 4B, served by Ollama on
> this laptop's CPU, no GPU. Here's the escalation specialist answering with sources, and the network guard log, which
> is empty: any connection off this machine would be blocked and recorded.
>
> On the same 24 held-out cases, cloud scored 0.71 and private 0.55. Three specialists matched the cloud exactly; the
> long-document ones fall behind on this hardware. A GPU server runs the same script with a larger model."

## 8. Models, cost, speed, close (4:15-4:45)

**Screen:** deck slide 9 (cost and latency), then the README quick start, then deck slide 10.

> "The models: NVIDIA's Nemotron 3.5 Super and Google's Gemini 3.5 Flash-Lite in the cloud, Qwen3 4B in private mode. On
> free tiers a run costs nothing. Python-only specialists answer in under a second; model-based ones take from half a
> minute to several minutes. One clone, one requirements file.
>
> Kaya: specialists Amber can rely on, with a person in the loop exactly where the evidence runs out."

---

## Editing checklist

- Total 4:45 or less, never over 5:00. If long, trim the demo scroll in segment 3 or the live step, never the narration.
- Show "sped up" whenever footage is accelerated, and the terminal clock during the private run.
- If anything was re-run after 2026-12-06, re-check the numbers against the files named at the top.
- Afterwards: `nmcli networking on`.
