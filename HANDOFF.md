# HANDOFF.md

Kaya Grand Challenge, Track 03 (Vertical Agents). Built autonomously by Claude Code from 2026-12-05 17:09 UTC to
2026-12-06 (see the `v1.0` tag). This file is for the people who push, record and submit.

## 1. What was built

A suite of procurement specialist agents served over MCP (`python -m kaya serve`), each with structured input and
output, verified citations, a confidence score and a `needs_review` / `not_found` route with a question for a person.
One code path, two profiles: **cloud** (free NVIDIA and Gemini APIs) and **private** (local open-weight model through
Ollama, network guard on, no internet).

- **Active (26):** all 10 Tier 1 (lead_time_predictor, vendor_discovery, vendor_prequalification,
  product_equivalents_finder, bid_leveling, submittal_compliance, schedule_delivery_risk, expediting_tracker,
  item_record_linker, price_escalation_analyzer), 9 Tier 2 (spec_requirements_extractor, submittal_register_builder,
  procurement_log_builder, sanctions_debarment_screen, bid_exclusions_extractor, bid_math_checker,
  commercial_terms_reviewer, submittal_review_drafter, quote_po_reconciler) and 7 Tier 3 (certification_check,
  country_of_origin_check, award_memo_writer, negotiation_brief, delivery_document_matcher, invoice_three_way_match,
  supplier_risk_monitor).
- **Beta, not shipped (4):** equipment_schedule_extractor, rfq_package_drafter, bidder_question_responder,
  addenda_ack_checker. Their input/output models exist; they were cut after a Claude usage limit and a 4-hour internet
  outage cost about 6.5 hours overnight (STATUS.md decisions 23, 25).
- **Cut entirely:** nothing else. The MCP server, eval scoreboard, demo chain, README, DATA.md and private deployment
  all shipped.

## 2. Held-out scoreboard (headline)

One run, 2026-12-06 03:05–03:37 UTC, on 166 held-out cases of the 26 active specialists (the 14 cases of the beta
specialists were not run). Held-out cases were built by separate agents, with different templates and formats, and were
never used for tuning. Models: `main` = NVIDIA `nvidia/nemotron-3.5-super-vl-120b-a12b`, `light` = Google
`gemini-3.5-flash-lite`. Full table: `evals/results/scoreboard.md` and README.

- Schema valid 100%; citation validity 100% wherever evidence was cited; traps handled 34 of 38.
- Invented entities: 0 for 25 specialists; **3** for product_equivalents_finder (one case: manufacturer/model strings
  that appear in no input document).
- Strong (≥ 0.9): vendor_prequalification 1.0, schedule_delivery_risk 1.0, submittal_register_builder 1.0,
  bid_exclusions_extractor 1.0, submittal_review_drafter 1.0, award_memo_writer 1.0, negotiation_brief 1.0,
  invoice_three_way_match 1.0, supplier_risk_monitor 1.0, sanctions_debarment_screen 0.97, commercial_terms_reviewer
  0.97, quote_po_reconciler 0.96, item_record_linker 0.93.
- **Tier 1 below its plan target (10.4):** bid_leveling 0.33 (target 0.9), vendor_discovery 0.43 (0.7),
  submittal_compliance 0.56 (0.85), product_equivalents_finder 0.74 (0.8), expediting_tracker 0.80 (0.9),
  price_escalation_analyzer 0.80 (0.9). Met: lead_time_predictor 0.80 (coverage target 0.8), vendor_prequalification,
  schedule_delivery_risk, item_record_linker 0.93 (0.9).
- **Lower Tier 2/3 scores (no held-out target):** spec_requirements_extractor 0.33, delivery_document_matcher 0.60,
  country_of_origin_check 0.67, bid_math_checker 0.72, procurement_log_builder 0.80, certification_check 0.88.
- Missed traps: expediting_tracker 1 of 2, bid_math_checker 0 of 1, delivery_document_matcher 0 of 1,
  country_of_origin_check 1 of 2.

We did not tune on these results (STATUS.md decision 34). The weak specialists are reported, not hidden.

## 3. Cloud versus private

<!-- PRIVATE -->
Generated 2026-12-06T07:16:40Z. Split: **heldout**, tier 1. Hardware: 13th Gen Intel(R) Core(TM) i5-1334U, 12 threads, 14.8 GiB RAM, no NVIDIA GPU, Linux 7.0.0-44-generic.
Models: cloud: nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b; private: ollama:kaya-private-fast.

Compared 13 cases over 5 specialists, only cases that ran in both profiles. Specialists that need web research are excluded on both sides (private mode has no web): none in this selection. `failed` counts runs that ended in status failed; they score 0 on the primary metric.

| specialist | n | primary cloud | primary private | difference | invented cloud / private | schema valid cloud / private | failed cloud / private | latency p50 / p95 s cloud | latency p50 / p95 s private | private tok/s (prompt / generation) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| lead_time_predictor | 3 | 1.0 | 1.0 | 0.0 | 0 / 0 | 1.0 / 1.0 | 0 / 0 | 0.04 / 0.1 | 0.01 / 0.02 | n/a / n/a |
| vendor_prequalification | 3 | 1.0 | 1.0 | 0.0 | 0 / 0 | 1.0 / 1.0 | 0 / 0 | 11.98 / 17.47 | 0.06 / 1.55 | n/a / n/a |
| product_equivalents_finder | 1 | 0.3333 | 0.0 | -0.3333 | 3 / 1 | 1.0 / 1.0 | 0 / 0 | 77.8 / 77.8 | 1112.79 / 1112.79 | 19.2 / 1.6 |
| submittal_compliance | 3 | 0.2407 | 0.0 | -0.2407 | 0 / 0 | 1.0 / 1.0 | 0 / 2 | 52.98 / 129.61 | 1799.11 / 1799.12 | 43.5 / 2.13 |
| schedule_delivery_risk | 3 | 1.0 | 1.0 | 0.0 | 0 / 0 | 1.0 / 1.0 | 0 / 0 | 35.61 / 49.31 | 80.9 / 106.1 | 41.4 / 5.65 |

**All compared cases.** Primary mean: cloud 0.7148, private 0.6, difference -0.1148 (mean of per-specialist means, n=13 cases). Invented entities: cloud 3, private 1. Private latency p50 54.76 s, p95 1799.11 s. Private speed: prompt 27.8 tok/s, generation 2.35 tok/s (Ollama counters).

Limitations: small n, so differences of a few points are noise; private runs use thinking off, at most 2 model calls per run and no tool phase, so specialists whose cloud path needs more turns are handicapped by design.
<!-- /PRIVATE -->

How this run was made: model `qwen3:4b` (alias `kaya-private-fast`), chosen over `qwen3.5:9b` because the 9B is about twice as slow on this CPU and would hit the 1,800 s run limit; thinking off; one case at a time. Claude Code stopped the run at about 07:10 UTC because the laptop ran out of memory (the local model server held about 11 GB next to the build tools). 13 of the 18 planned cases had finished; bid_leveling was not reached and product_equivalents_finder has n=1. vendor_discovery is excluded because it needs the web. Treat these numbers as a small sample.

Hardware: CPU-only laptop, 13th Gen Intel i5-1334U (12 threads), 14 GiB usable RAM, no GPU. One command:
`bash scripts/deploy_private.sh` (needs Ollama installed; pulls `qwen3.5:9b` once). Network guard: zero violations in
every private run.

## 4. Quota and cost

<!-- QUOTA -->
```
Quota day 2026-12-05 (starts 08:00 UTC). Profile cloud. Tag untagged (cap none).

Model calls (attempts, failed included):
  gemini:gemini-3.5-flash-lite                            last minute   0   today   141
  gemini:gemini-3.6-flash                                 last minute   0   today    34
  nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b           last minute   0   today   455
  ollama:kaya-private                                     last minute   0   today     1
  ollama:kaya-private-fast                                last minute   0   today    34

Main-role calls per tag today: EVAL-HO=210, EVAL-HO-PRIV=16, ORCH=5, WP-0=26, WP-A=43, WP-B=51, WP-C=11, WP-D=8, WP-E=24, WP-F=40, WP-G=27, WP-P=19

Ledger today: 653 LLM attempts (547 ok), 1855658 input / 2633552 output tokens, paid-equivalent $0.6377
  ok calls by tag/role: EVAL-HO-PRIV/main=10, EVAL-HO/light=23, EVAL-HO/main=183, ORCH/main=2, WP-0/light=4, WP-0/main=11, WP-A/light=16, WP-A/main=50, WP-B/light=30, WP-B/main=30, WP-C/light=3, WP-C/main=9, WP-D/light=10, WP-D/main=15, WP-E/light=18, WP-E/main=24, WP-F/light=25, WP-F/main=37, WP-G/light=10, WP-G/main=26, WP-P/main=11
Web searches this month: tavily 130, ddgs 0

Circuit breakers:
  gemini:gemini-3.5-flash-lite                            closed failures=0
  gemini:gemini-3.6-flash                                 closed failures=6  last error: rate limited: Error code: 429
  nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b           closed failures=3  last error: APITimeoutError: Request timed out.
  ollama:kaya-private                                     closed failures=0
  ollama:kaya-private-fast                                closed failures=0
```
<!-- /QUOTA -->

All calls ran on free tiers ($0). Paid-equivalent cost is computed only where a paid list price exists (Gemini); the
NVIDIA free endpoint has no published paid price ("not priced").

## 5. People steps (Sunday, after this file)

1. Read this file and skim `README.md`.
2. Push: `git push origin main --tags`, then make the GitHub repo public or share it with the judges.
3. Record the demo video (5 minutes or less) following `demo/VIDEO_SCRIPT.md`. It includes a 40-second private-mode
   segment recorded with networking switched off. Pre-warm the local model first, as the script says.
4. Open `deck/deck.pptx`: add team names, affiliations and division on slide 1; check the hardware line on the private
   deployment slide (slide 8).
5. Submit the form: repo link, video, deck, track "Track 03: Vertical Agents", division and team details.

The watchdog (`scripts/keep_building.sh`) stops by itself once this file exists (it was drafted as HANDOFF.draft.md so the watchdog kept running); `touch runs/STOP_WATCHDOG` stops it
at once.

## 6. Known issues

- **Gemini free tier:** Gemini 3.6 Flash allowed only 20 requests a day on our project, so the cloud `main` model is
  the NVIDIA one. Other models will score differently; the README says so.
- **Slow models:** nemotron takes 30 s to 8 min per call; the private profile on this CPU takes minutes per case.
- **Weak specialists:** see section 2. Known causes found on dev: submittal_compliance's spec-only route (no
  requirement list given) is slow and weak; wide real PDF bid tabs parse only when pdfplumber detects the table;
  vendor_discovery depends on live web search quality.
- **Not implemented:** OSHA safety and contractor-licence checks (always `not_run`), SAM.gov exclusions, live EDGAR,
  vLLM for the private profile, newer-data web search for lead times.
- **Private mode:** web checks are `not_run`; a sanctions-only check on a fictional vendor passes because nothing can
  show it does not exist.
- **Dev sets are small** (2–8 cases per specialist), so calibration changed only two thresholds (STATUS.md decision 30).
- `evals/heldout/` is committed now, after the final runs, so the held-out cases are public from here on.

## 7. Where things are

`STATUS.md` (every decision with its reason), `plan.md` (the spec), `evals/ANSWER_KEYS.md` (answer-key contract),
`evals/results/` (scoreboards, calibration, private vs cloud), `demo/out/report.html` (demo with clickable citations;
`python -m kaya demo --replay` re-runs it with no key), `docs/MCP_SETUP.md`, `docs/PRIVATE_DEPLOYMENT.md`.
