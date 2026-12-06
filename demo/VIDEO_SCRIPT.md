# Demo video script: 4:55 (limit 5:00), recorded in 3 parts

How to read this: every segment is split into beats. Each beat says **when** it starts, what to **SHOW** on screen and
what to **SAY** over it. Say only the words in quotes (about 140 words a minute).

## The 3 parts (no cutting inside a part)

| Part | Segments | Video time | Wi-Fi | Ends when |
| --- | --- | --- | --- | --- |
| **Part 1** | 1-6: problem, suite, demo, trust, depth, accuracy | 0:00-3:25 | on | you finish segment 6 |
| **Part 2** | 7, first half: Wi-Fi off, start the private run | 3:25-3:40 | turned off on camera | you press Enter on the private run: **stop recording** |
| *(off camera)* | wait 1-3 minutes until the answer has printed | | off | |
| **Part 3** | 7, second half, then 8-9: answer, guard log, cost, Round 2, close | 3:40-4:55 | off | the closing line |

**Who records where (we are in two places):**

| Part | Recorded with | Screen | Voices |
| --- | --- | --- | --- |
| Part 1 | Zoom call, recorded locally by the friend, who hosts and shares the screen | Friend's Ubuntu laptop; the friend does every SHOW action | Segments 1-4: teammate on the call. Segments 5-6: friend. |
| Parts 2-3 | OBS on the friend's laptop, Wi-Fi off (Zoom would drop) | Friend's laptop | Friend |

Zoom settings:
- Recording: **Record on this computer**.
- Settings → Recording: turn off "Place video next to the shared screen"; turn on "Optimize for 3rd party video
  editor".
- Mute whoever is not speaking. Use a terminal font of 20 pt or more, because Zoom compresses text.
- **Before Part 1, rebuild the deck with the team names** (FIXES.md A1). Slide 1 is the first thing on screen.

Join the Zoom MP4 and the OBS MKV with a re-encode, because they come from different recorders:
```bash
ffmpeg -i part1.mp4 -i part23.mkv -filter_complex "[0:v]scale=1920:1080,setsar=1,fps=30[v0];[1:v]scale=1920:1080,setsar=1,fps=30[v1];[v0][0:a][v1][1:a]concat=n=2:v=1:a=1[v][a]" -map "[v]" -map "[a]" kaya_demo.mp4
```

Editing is just joining the files end to end and trimming the start and end of each. If your recorder can pause
(OBS can), pause during the wait instead of stopping; then Parts 2 and 3 are one file and there are only 2 parts.

Nothing needs speeding up:
- The demo replay prints all 10 steps in about 3 seconds.
- The live cloud step runs in a second terminal tab while you talk, so it has finished when you get to it.
- The private run's wait falls between Part 2 and Part 3, and `time` prints the real duration, so the gap is honest.

| # | Segment | Time | Main screen |
| --- | --- | --- | --- |
| 1 | The problem | 0:00-0:15 | Deck slides 1-2 |
| 2 | One suite for Amber | 0:15-0:35 | Terminal, MCP config |
| 3 | One project, start to finish | 0:35-1:55 | Terminal demo, report.html, live step |
| 4 | When it is not sure | 1:55-2:30 | report.html |
| 5 | Deeper than an API call | 2:30-2:50 | Deck slide 4 |
| 6 | Held-out accuracy | 2:50-3:25 | Deck slide 7 |
| 7 | Private mode, offline | 3:25-4:05 | Terminal (Wi-Fi off), deck slide 8 |
| 8 | Models, cost, speed | 4:05-4:30 | Deck slide 9, README |
| 9 | Round 2 and close | 4:30-4:55 | Deck slide 10, FUTURE_WORK.md, deck slide 1 |

---

## Before you record (about 25 minutes, on the Ubuntu laptop)

- [ ] Close Chrome, WhatsApp and other heavy apps (the local model needs about 7 GB of RAM).
- [ ] Use a terminal font of 18 pt or more. Never show `.env` or any key.
- [ ] Build the demo report:
  ```bash
  .venv/bin/python -m kaya demo --replay
  ```
  Then open `demo/out/report.html` in a browser tab (not Chrome; Firefox is lighter).
- [ ] Open these as **local files** in VS Code or a viewer, not on GitHub, because Wi-Fi is off for Part 3:
  - `deck/deck.pptx`
  - `docs/MCP_SETUP.md`, scrolled to the `mcpServers` block
  - `README.md`, scrolled to "Quick start"
  - `docs/FUTURE_WORK.md`
- [ ] Ten minutes before recording, load the local model:
  ```bash
  ollama run kaya-private-fast "ok" --keepalive 60m
  ollama ps        # should list kaya-private-fast
  ```
- [ ] Do a private dry run **with Wi-Fi off**, so you know it works and how long it takes (1-3 min), then turn Wi-Fi
  back on:
  ```bash
  nmcli networking off
  time KAYA_MODEL_PRIVATE_OVERRIDE=kaya-private-fast .venv/bin/python -m kaya --profile private run price_escalation_analyzer --input evals/dev/price_escalation_analyzer/pe_dev_001/case.json
  nmcli networking on
  ```
  - Keep `KAYA_MODEL_PRIVATE_OVERRIDE=kaya-private-fast`. Without it, the run uses the 9B model, not the 4B we talk
    about.
  - **Do not** run `scripts/deploy_private.sh` without flags. It loads the 9B model too, and this laptop already ran
    out of memory once.
- [ ] Set up the terminal with **two tabs**:
  - **Tab 1:** empty prompt, for `kaya list` and the demo.
  - **Tab 2:** this command typed but **not run yet**:
    ```bash
    .venv/bin/python -m kaya run schedule_delivery_risk --input evals/dev/schedule_delivery_risk/sd_dev_001/case.json
    ```
- [ ] Clear old output: `clear` in both tabs.

---

# PART 1 (Wi-Fi on): segments 1-6, 0:00-3:25

## 1. The problem (0:00-0:15)

**1a · 0:00**
- **SHOW:** Deck slide 1 (title).
- **SAY:** "On a construction project, schedules slip in procurement:"

**1b · 0:04**
- **SHOW:** Deck slide 2 (the problem).
- **SAY:** "a late generator, a submittal that misses the spec, a bid that looks cheapest until the scope is leveled.
  Kaya does that checking, and shows its evidence."

## 2. One suite for Amber (0:15-0:35)

**2a · 0:15**
- **SHOW:** Terminal tab 1. Run:
  ```bash
  .venv/bin/python -m kaya list
  ```
- **SAY:** "Kaya is 26 procurement specialists, including all seven the brief names, served as one MCP server that
  Amber can call. They share one data format, so one specialist's output feeds the next."

**2b · 0:30**
- **SHOW:** `docs/MCP_SETUP.md`, the `mcpServers` block (about 5 s).
- **SAY:** "A few lines of config connect it to any MCP client."

## 3. One project, start to finish (0:35-1:55)

**3a · 0:35**
- **SHOW:** Terminal **tab 2**: press Enter on the live command (it now runs in the background). Switch to **tab 1**
  and run:
  ```bash
  .venv/bin/python -m kaya demo --replay
  ```
  The 10 steps print in about 3 seconds; scroll slowly through them while you talk.
- **SAY:** "Here is one electrical package for a data centre, from spec to price claim. The spec is a real public one,
  UFGS 26 33 53, and so is the UPS data sheet; the bids, emails and purchase orders are synthetic."

**3b · 0:50**
- **SHOW:** `report.html`, card **#1** ("122 requirements").
- **SAY:** "The spec extractor pulls 122 UPS requirements, and those feed the compliance check of the UPS data sheet."

**3c · 0:58**
- **SHOW:** Card **#6**, then card **#7b**.
- **SAY:** "Vendor discovery finds switchgear suppliers on the web, and pre-qualification screens them against sanctions
  and debarment lists."

**3d · 1:06**
- **SHOW:** Card **#15** ("27 citations").
- **SAY:** "Bid leveling puts three bids on a common scope and recommends the lowest leveled total, with 27 citations."

**3e · 1:14**
- **SHOW:** Card **#5**, the generator line (P10 42.5, P50 79.7, P90 119.9 weeks).
- **SAY:** "Lead times come as ranges, not guesses: this generator is 43 to 120 weeks, about 80 at the median."

**3f · 1:22**
- **SHOW:** Card **#24** ("late 23.0 days").
- **SAY:** "Schedule risk finds a generator arriving 23 days late, which pushes energization by 23 days."

**3g · 1:30**
- **SHOW:** Card **#29** ("justified 3.41 percent").
- **SAY:** "And a supplier's 6 percent escalation claim: Kaya finds about 3.4 percent justified by the index."

**3h · 1:38**
- **SHOW:** Terminal **tab 2**. The live run should have finished; scroll through its answer until 1:55.
- **SAY:** "That replay used cached answers, so it runs with no key. Here is one step running live on the cloud model."
- **If tab 2 is still running:** show it anyway (the line is still true) and move on after the line.
- **If it shows an error:** don't switch to tab 2. Skip the 3h line and go straight to 4a.

## 4. When it is not sure (1:55-2:30)

**4a · 1:55**
- **SHOW:** `report.html`, card **#15**. Open its citations and click one, so the quote and its page show.
- **SAY:** "Every finding carries a verbatim quote and its location. A validator checks the quote is really there; the
  model never marks its own work verified."

**4b · 2:08**
- **SHOW:** Card **#7a** (needs_review, confidence 0.60), its "needs a person" line.
- **SAY:** "When the evidence runs out, it stops. This vendor passed the sanctions screens, but four checks couldn't
  run, so it won't call that a pass; it asks a person which to finish."

**4c · 2:22**
- **SHOW:** Card **#21** (needs_review, confidence 0.81, threshold 0.85).
- **SAY:** "Here, confidence is below a calibrated threshold, so it goes to review instead of guessing."

## 5. Deeper than an API call (2:30-2:50)

**5a · 2:30**
- **SHOW:** Deck slide 4 (architecture).
- **SAY:** "Under the hood: Python does every calculation, the model only reads and judges. Scanned pages are read with
  OCR. An item linker matches the same equipment across specs, bids, purchase orders, deliveries and invoices. And every
  step of every run is logged."

## 6. Held-out accuracy (2:50-3:25)

**6a · 2:50**
- **SHOW:** Deck slide 7 (held-out chart).
- **SAY:** "We tested on 166 held-out cases, built separately from our development cases, scored once, with no tuning
  after. Thirteen specialists scored 0.9 or higher. Every output was valid, every citation present was verified, and 34
  of 38 trap cases were caught. Twenty-five of 26 specialists invented nothing. Six of the ten Tier 1 specialists are
  below target, bid leveling, vendor discovery and submittal compliance most of all, and the scoreboard says so
  plainly."

**Stop recording. End of Part 1.**

---

# PART 2 (Wi-Fi off on camera): first half of segment 7, 3:25-3:40

Before you start: `clear` in tab 1.

**7a · 3:25**
- **SHOW:** Turn Wi-Fi off on camera (click the Wi-Fi icon off, or run `nmcli networking off`). Then run:
  ```bash
  ollama ps
  bash scripts/deploy_private.sh --print-config
  ```
  `ollama ps` shows the model loaded on this machine; `--print-config` prints the private MCP config instantly.
- **SAY:** "Networking is off. The private profile deploys with one script and runs an open-weight model, Qwen3 4B,
  served by Ollama on this laptop's CPU, no GPU."

**7b-start · 3:38**
- **SHOW:** Run this, then **stop recording** as soon as it has started:
  ```bash
  time KAYA_MODEL_PRIVATE_OVERRIDE=kaya-private-fast .venv/bin/python -m kaya --profile private run price_escalation_analyzer --input evals/dev/price_escalation_analyzer/pe_dev_001/case.json
  ```
- **SAY:** nothing.

**Stop recording. End of Part 2.** Keep Wi-Fi off and wait until the answer and the `real ...` time line have printed
(1-3 minutes).

**If it fails or takes more than 5 minutes:** run the command below instead, which answers in under a second, and
re-record Part 2 with it. In 7b, say "the lead-time specialist" instead of "the escalation specialist".
```bash
time KAYA_MODEL_PRIVATE_OVERRIDE=kaya-private-fast .venv/bin/python -m kaya --profile private run lead_time_predictor --input evals/dev/lead_time_predictor/lt_dev_001/case.json
```

---

# PART 3 (Wi-Fi still off): rest of segment 7, then 8-9, 3:40-4:55

**7b · 3:40**
- **SHOW:** The finished terminal output: scroll through the answer and its citations, ending on the `real` time line.
- **SAY:** "That took about [read the minutes from the `real` line] minutes on this laptop's CPU. Here's the escalation
  specialist answering with sources,"

**7c · 3:50**
- **SHOW:** Run:
  ```bash
  cat runs/private_violations.jsonl
  ```
  Empty output or "No such file" means zero violations.
- **SAY:** "and the network guard log, which is empty: any connection off this machine would be blocked and recorded."

**7d · 3:57**
- **SHOW:** Deck slide 8 (private vs cloud table).
- **SAY:** "On the same 24 held-out cases, cloud scored 0.71 and private 0.55; three specialists matched the cloud
  exactly."

## 8. Models, cost, speed (4:05-4:30)

**8a · 4:05**
- **SHOW:** Deck slide 9 (cost and latency table).
- **SAY:** "The models: NVIDIA's Nemotron 3.5 Super and Google's Gemini 3.5 Flash-Lite in the cloud, Qwen3 4B in
  private mode. Every model call ran on free tiers, so a run cost nothing. Python-only specialists answer in under a
  second, model-based ones in seconds to several minutes."

**8b · 4:25**
- **SHOW:** `README.md`, the "Quick start" block.
- **SAY:** "One clone, one requirements file."

## 9. Round 2 and close (4:30-4:55)

**9a · 4:30**
- **SHOW:** Deck slide 10 (Round 2 roadmap), then scroll `docs/FUTURE_WORK.md`: the section 3 headings, then section
  5, "Order of work".
- **SAY:** "Round 2 is planned from recent research: bid tables parsed several ways and checked by arithmetic, specs
  read paragraph by paragraph, and a small model that checks every quote supports its finding, all measured on a fresh
  held-out set."

**9b · 4:48**
- **SHOW:** Deck slide 1 (title).
- **SAY:** "Kaya: specialists Amber can rely on, with a person exactly where the evidence runs out."

**Stop recording. End of Part 3.**

---

## After recording

- [ ] Join Part 1, Part 2 and Part 3 end to end, trimming only the start and end of each file. The total is about
  4:55 and must not pass 5:00. If it is long, re-record Part 1 without beat 3h rather than cutting inside it.
- [ ] Check that no `.env`, keys or personal details are visible anywhere.
- [ ] Turn Wi-Fi back on: `nmcli networking on`.
- [ ] If `git status` shows `config/capabilities.json` changed, run `git checkout config/capabilities.json`.
- [ ] Upload to YouTube (Unlisted is fine) and paste the link into the form.
