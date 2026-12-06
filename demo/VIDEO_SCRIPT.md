# Demo video script (4:35; the limit is 5:00)

**Who uses this:** the person recording and the narrator. **Who watches:** the Kaya judges, who score accuracy (40%),
customer value (30%), trustworthiness (20%) and build quality (10%), and asked for "the agent solving a realistic
example from start to finish". The script spends its time in that order of value.

Rules for the recording:
- Say only what is on screen or in the repo. Every number below comes from `demo/out/transcript.txt`,
  `evals/results/scoreboard.md` or `evals/results/private_vs_cloud.md` (checked 2026-12-06).
- Narration is about 140 words a minute. Each segment's script fits its time; do not add lines.
- Never show `.env`, API keys, or personal details. Terminal font at least 18 pt.

| Segment | Time | Length | Scores on |
| --- | --- | --- | --- |
| 1. The problem | 0:00-0:20 | 20 s | customer value |
| 2. What Kaya is | 0:20-0:40 | 20 s | build quality |
| 3. One project, start to finish | 0:40-2:00 | 80 s | customer value, accuracy |
| 4. When it is not sure | 2:00-2:35 | 35 s | trustworthiness |
| 5. Held-out accuracy, honestly | 2:35-3:15 | 40 s | accuracy |
| 6. Private mode, offline | 3:15-4:05 | 50 s | the brief's private-deployment specialist |
| 7. Cost, running it, close | 4:05-4:35 | 30 s | build quality |

---

## Before recording (not on camera, about 15 minutes)

1. Close Chrome, WhatsApp and other heavy apps: the local model needs about 7 GB of RAM.
2. Build the demo report once: `.venv/bin/python -m kaya demo --replay`. Open `demo/out/report.html` in a browser tab.
3. Open `evals/results/scoreboard.md` (or deck slide 7) and `deck/deck.pptx` in viewers, ready to switch to.
4. Optional for segment 2: an MCP client (Claude Desktop or Claude Code) set up as in `docs/MCP_SETUP.md`.
5. **Pre-warm the local model** about 10 minutes before segment 6: `ollama run kaya-private-fast "ok" --keepalive 30m`,
   then `ollama ps` should list it.
6. Record segment 6 **separately, with networking off**, and cut it in. Record the other segments in one take if you can.

---

## 1. The problem (0:00-0:20)

**Screen:** deck slide 1 (title), then slide 2 (the procurement problem).

> "On a construction project, procurement is where schedules slip: a late generator, a submittal that doesn't match the
> spec, a bid that looks cheapest until you level the scope. Teams check all of this by hand. Kaya does that checking,
> and shows its evidence."

## 2. What Kaya is (0:20-0:40)

**Screen:** terminal, run `.venv/bin/python -m kaya list`. Optionally, cut to the MCP client listing the same tools.

> "Kaya is a suite of 26 procurement specialists. Any agent, like Amber, can call them over MCP. Each one takes
> structured input, returns structured output, cites its sources, gives a confidence score, and hands the decision to a
> person when it isn't sure."

## 3. One project, start to finish (0:40-2:00)

**Screen:** terminal, run `.venv/bin/python -m kaya demo --replay`. Let the ten steps scroll (speed up the scroll in
editing if needed, keep the narration at normal speed). Then switch to `demo/out/report.html` and scroll through the
cards for steps #1, #15, #24 and #29.

> "Here is one electrical package for a data centre, from spec to price claim. The spec is a real public one, UFGS
> 26 33 53; the bids, data sheets, emails and purchase orders are synthetic.
>
> First, the spec requirements extractor pulls 122 requirements for the UPS. Those feed the submittal compliance check
> of the UPS data sheet. Vendor discovery finds switchgear suppliers on the web, and pre-qualification screens them
> against sanctions and debarment lists.
>
> Bid leveling puts three switchgear bids on a common scope and recommends the lowest leveled total, with 27 citations.
> Lead times come from published reference data. The expediting tracker reads supplier emails against the purchase
> orders, and schedule risk finds that a generator arriving 23 days late pushes the energization milestone by 23 days.
>
> Last, a supplier asks for 6 percent price escalation. Kaya finds about 3.4 percent justified by the price index, and
> says so with its sources.
>
> This replay uses cached model answers, so it runs with no API key and no internet."

## 4. When it is not sure (2:00-2:35)

**Screen:** report.html. Open the bid leveling card's citations and click one, to show the quoted text and its location.
Then go to step **#7a vendor_prequalification** (status needs_review, confidence 0.60) and show its "needs a person"
line. Then step **#21 submittal_compliance** (needs_review, confidence 0.81 below the 0.85 threshold).

> "Every finding has a verbatim quote and where it came from. A validator checks the quote really is there; the model
> never marks its own work as verified.
>
> And when the evidence runs out, it stops. This vendor passed the sanctions screens, but four checks couldn't run, so
> it doesn't call that a pass. It asks a person which checks to finish by hand. Here, the compliance result is below its
> confidence threshold, so it goes to review instead of guessing."

## 5. Held-out accuracy, honestly (2:35-3:15)

**Screen:** deck slide 7, or `evals/results/scoreboard.md` held-out rows.

> "We scored Kaya on 166 held-out cases, built separately from our development cases, in one run with no tuning
> afterwards. Every output was schema-valid. Every citation present was verified. Trap cases were handled in 34 of 38.
> One specialist invented three entities; every other one invented none.
>
> We report the weak spots too. Four of the ten Tier 1 specialists met their targets. Bid leveling, vendor discovery
> and submittal compliance are below target, and the scoreboard says so."

## 6. Private mode, offline (3:15-4:05), recorded with networking off

**Setup:** show the network icon turned off, or run `nmcli networking off` (restore afterwards with
`nmcli networking on`). The local model is already pre-warmed.

**Screen and commands:**
1. `bash scripts/deploy_private.sh --no-serve --skip-smoke` (checks Ollama and the model; downloads nothing).
2. `.venv/bin/python -m kaya --profile private run price_escalation_analyzer --input evals/dev/price_escalation_analyzer/pe_dev_001/case.json`
   This takes one to three minutes on this laptop. Keep the terminal clock visible, cut the wait in editing, and show
   the answer with its citations.
3. `cat runs/private_violations.jsonl` (empty or "No such file": zero network violations).
4. Deck slide 8 (private deployment) for the comparison numbers.

> "Networking is off. One command brings up the private profile: an open-weight model, Qwen3 4B, served locally by
> Ollama, on a laptop CPU with no GPU. Here's the price escalation specialist answering with its sources, and the
> network guard log, which is empty: any connection off this machine would be blocked and recorded.
>
> On the same 24 held-out cases, the cloud scored 0.71 and the private model 0.55. Three specialists matched the cloud
> exactly; the long-document ones fall behind on this hardware. A GPU server runs the same script with a bigger model."

(Edited-out wait: say nothing about speed beyond what is on screen. The report's private p50 is about 4 minutes per
case.)

## 7. Cost, running it, close (4:05-4:35)

**Screen:** deck slide 9 (cost and latency), then the README's quick start, then deck slide 10.

> "The whole build ran on free tiers, so each run costs nothing; private mode costs only the hardware. Simple
> specialists answer in under a second; model-based ones take from half a minute to several minutes. It installs from a
> clean clone with one requirements file.
>
> Kaya: specialists Amber can call without someone re-checking every answer, and with a person in the loop exactly
> where the evidence runs out."

---

## Editing checklist

- Total length 4:35 or less; never over 5:00. If you run long, shorten segment 3's scroll, not the narration.
- Mark speed-ups on screen ("sped up") so nothing looks faster than it is.
- Check each number against the files named at the top if anything was re-run after 2026-12-06.
- Afterwards: `nmcli networking on`.
