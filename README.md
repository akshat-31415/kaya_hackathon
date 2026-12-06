# PiedPiper: procurement specialist agents over MCP (Kaya Grand Challenge, Track 03)

PiedPiper is a suite of 26 procurement specialist agents for Amber, Kaya's procurement orchestrator, covering construction and data-center
projects from specification to invoice. Each specialist does one job (extract spec requirements, level bids, flag
long-lead items, screen sanctions, check a submittal, and so on), is served as one MCP tool (and a CLI command), takes
structured input and returns a structured, validated JSON envelope. Every finding carries a verbatim quote and a
locator (document and page, file and row, or URL); only a grounding validator, never the model, marks a quote
`verified`. When the evidence is thin the specialist returns `needs_review` or `not_found` with a question for a
person instead of a guess. Arithmetic, dates, critical-path math, list screening and unit conversion are done in
Python; the model reads, extracts and judges. There are two deployment profiles: `cloud` (OpenAI-compatible APIs, free
tiers by default) and `private` (a local open-weight model through Ollama, no internet).

Read the limitations section along with the accuracy numbers: the scores are from one run, on our own configuration, on
small held-out sets, and several specialists are below target.

## Quick start

```bash
python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m kaya list              # the 26 active specialists (add --all for the 4 beta ones)
.venv/bin/python -m kaya demo --replay     # whole demo chain from saved answers: no key, no network, no cost
```

`demo --replay` writes `demo/out/report.html` and `demo/out/transcript.txt`. Without `--replay`, `python -m kaya demo`
runs the chain live against your configured provider (see "Use your own key") and refreshes the saved answers.
To call one specialist from a shell: `.venv/bin/python -m kaya run <id> --input input.json` (`python -m kaya --help`
lists the rest). Python 3.14 was used for the measured runs; 3.10 or later is required by `requirements.txt`.

## Specialists

26 are active (served over MCP). The table is generated from `kaya/specialists/*/spec.yaml`; the Input and Output
columns are condensed from the same descriptions (a trailing "..." means the description continues), and the exact
schemas are in each specialist's `models.py`. Tier 1 are the most important jobs, Tier 3 are smoke-level.

| # | id | Tier | What it does | Input | Output |
| --- | --- | --- | --- | --- | --- |
| 1 | `spec_requirements_extractor` | 2 | Reads one specification section (UFGS SpecsIntact .SEC XML, or a spec PDF with numbered paragraphs) and returns its requirements | a spec document and an optional focus topic (e.g. "ratings") | the section number and title and a list of SpecRequirement items (paragraph ref, parameter, value, unit, comparator, mandatory flag) ... |
| 2 | `submittal_register_builder` | 2 | Builds a submittal register from specification sections (UFGS SpecsIntact XML or spec PDF) | the spec documents | every required submittal found in each SUBMITTALS paragraph with section, paragraph reference, description, SD type (SD-01 to SD-11) ... |
| 4 | `procurement_log_builder` | 2 | Builds a procurement log from items with need-on-site dates and lead-time estimates | items, an optional schedule and lead times | per item, the need-by date, latest order dates at P50 and P90 lead times, days of float, a long-lead flag and an on_track, at_risk or late status |
| 5 | `lead_time_predictor` | 1 | Estimates the delivery lead time of an item as a P10, P50 and P90 range in weeks | an item, optional category, region and order date | the category, the range, drivers, number of reference data points and the method; with fewer than two reference rows it returns needs_review |
| 6 | `vendor_discovery` | 1 | Finds vendors, manufacturers or subcontractors for a stated need and region using web search | the need, category, region, a count and names to exclude | vendors whose names appear in a fetched page, with website, location, relevance reason and citations; without web search it returns needs_review |
| 7 | `vendor_prequalification` | 1 | Pre-qualifies one vendor across sanctions, debarment, safety (OSHA), license, financial and adverse-news checks | a vendor (name, optional country and state) and optionally a subset of checks | a scorecard with pass, flag, fail or not_run per check, an overall pass, flag or fail, and reasons |
| 8 | `sanctions_debarment_screen` | 2 | Screens company or person names against the OFAC SDN list and the trade.gov Consolidated Screening List (BIS Entity, Denied Persons and Unverified lists, State Department ITAR debarred, and others) with legal-suffix normalisation, alias matching and a fuzzy score | a list of names and optionally countries | the matches (score at least 85, with list name, matched entry, programs and a citation of the list row) and the names with no match |
| 9 | `product_equivalents_finder` | 1 | Finds products equivalent to a specified one against a list of requirements | the specified product, requirements, optional local data sheets, a count and whether to use the web | alternatives whose model numbers appear in a source, with a per-requirement meets, falls_short or unknown status and an overall judgement |
| 10 | `certification_check` | 3 | Checks whether claimed certifications or listings for a product are supported by documents | the product, the claims and documents | each claim as confirmed, not_found or contradicted with a citation |
| 11 | `country_of_origin_check` | 3 | Looks for a product's country of origin and any domestic-content claim in documents | the product and documents | the origin and claim as quoted, or nothing when the documents do not say |
| 15 | `bid_leveling` | 1 | Levels 2-10 bids (PDF or XLSX) for one package against a common list of scope items | the package scope items, the bid documents and a currency | the scope-by-bidder matrix, exclusions with quotes, math errors, adjustments, base and leveled totals, and reasons and risks ... |
| 16 | `bid_exclusions_extractor` | 2 | Extracts exclusions, clarifications, conditions, assumptions, alternates and validity statements from one bid (PDF or XLSX), including ones buried in letter prose | the bid document | the bidder and a list of typed statements, each a verbatim sentence with its page or sheet and row; needs_review when the bid has no readable text |
| 17 | `bid_math_checker` | 2 | Recomputes bid arithmetic and flags anomalies, in Python | bid documents (PDF, XLSX or CSV price tables, including bid tabs) or already extracted bid lines | errors of kind extension, sum, unit_mismatch, outlier (a unit price above 2x or below 0.5x the median of the other bidders) or unbalanced (a price far above the others ... |
| 18 | `commercial_terms_reviewer` | 2 | Reviews a quote's commercial terms against the standard terms checklist | the terms document | clauses by topic (payment, warranty, liquidated damages and others) with quoted text, risk level, deviation and recommendation |
| 19 | `award_memo_writer` | 3 | Writes an award memo from a bid_leveling result and optional vendor_prequalification results | the bid_leveling result | the recommended bidder (taken from the comparison, never chosen by the model), the memo in Markdown with a computed price comparison table ... |
| 20 | `negotiation_brief` | 3 | Prepares negotiation points from a bid_leveling result | the bid_leveling result | per bidder, asks (confirm excluded scope, remove conditions, close the price gap), leverage points and evidence ids ... |
| 21 | `submittal_compliance` | 1 | Checks a contractor submittal (manufacturer data sheet as PDF or XLSX) against specification requirements | the submittal documents and either a list of requirements or a spec document to extract them from | per requirement, complies, deviates, missing or not_applicable with the spec value ... |
| 22 | `submittal_review_drafter` | 2 | Drafts the review stamp and comments for a submittal from a submittal_compliance result | the submittal_compliance result | one comment per deviating or missing item, written for the submitting contractor |
| 23 | `quote_po_reconciler` | 2 | Compares a vendor quote with the PO issued against it | both documents | mismatches in quantity, unit price, extension, model, delivery date, payment terms or incoterms, with the lines affected and citations to both |
| 24 | `schedule_delivery_risk` | 1 | Assesses which late deliveries threaten project milestones using critical-path analysis in Python | a schedule CSV, project start, milestones, POs and optional expediting updates and lead times | ranked at-risk items with delay, float, criticality, milestone impact and actions, plus impact per milestone |
| 25 | `expediting_tracker` | 1 | Tracks PO delivery promises from supplier emails with a persistent, idempotent state | a state id, POs and new messages | changes to promised dates, quantities and status, slips against need dates, drafted chase emails and the state version |
| 26 | `item_record_linker` | 1 | Links records about the same item across spec, bid, PO, submittal, delivery and invoice systems | the records | clusters with a shared item key, unmatched records and ambiguous groups; records with different model numbers or ratings are never merged |
| 27 | `delivery_document_matcher` | 3 | Matches the lines of a delivery ticket or packing list to open PO lines | the delivery document and POs | per line the matched PO line and a status of match, qty_mismatch, model_mismatch, rating_mismatch or unknown_item |
| 28 | `invoice_three_way_match` | 3 | Matches an invoice against its PO and the goods receipt | the invoice, the PO and the received quantities | discrepancies and whether the invoice can be approved |
| 29 | `price_escalation_analyzer` | 1 | Tests a supplier's price escalation claim against the contract clause and published index values | the PO line price, the claim and the clause document | the clause terms, index values used, justified percentage and amount computed in Python, the difference from the request and a verdict |
| 30 | `supplier_risk_monitor` | 3 | Looks for recent risk events for named suppliers using web search | vendor names and a start date | alerts such as bankruptcy, plant outage, strike, recall, acquisition or sanction, each with a source URL; an unknown vendor yields no alerts |

**Beta, not shipped.** These four have schemas, `spec.yaml` and prompts but were cut for time (STATUS.md decision 23).
They are not exposed over MCP unless `KAYA_INCLUDE_BETA=1`, have no held-out numbers, and should not be relied on.

- #3 `equipment_schedule_extractor` (Tier 3): Reads an equipment schedule table from a PDF or XLSX
- #12 `rfq_package_drafter` (Tier 2): Drafts an RFQ package from requirements and scope items
- #13 `bidder_question_responder` (Tier 3): Answers a bidder's question from specification documents
- #14 `addenda_ack_checker` (Tier 3): Checks which addenda each bid acknowledges

Outputs chain: for example `bid_leveling` feeds `award_memo_writer` and `negotiation_brief`, `submittal_compliance`
feeds `submittal_review_drafter`, and `spec_requirements_extractor` can feed `submittal_compliance`. The demo chain
(`demo/run_demo.py`) runs 10 steps on a data-center electrical package built from public and synthetic documents.

## MCP setup

Any MCP client that can start a local command (Claude Desktop, Claude Code, Cursor, Amber's connector) can use the
suite. Setup for the cloud and private profiles, with client JSON, is in [`docs/MCP_SETUP.md`](docs/MCP_SETUP.md).
In short: the server command is `<abs>/.venv/bin/python -m kaya serve` (the private profile is selected with
`--profile private`; see that file for the exact form), one tool per active specialist, and the server writes nothing
but protocol messages to stdout.

## Use your own key

The cloud profile talks to any OpenAI-compatible endpoint through one client, so the model is configuration, not
code. In `.env` (copy `.env.example`; `.env` is git-ignored) set `KAYA_CLOUD_PROVIDER`, that provider's key and
`KAYA_MODEL_MAIN` (optionally `KAYA_MODEL_LIGHT`), then run `.venv/bin/python scripts/api_check.py`. The check
probes which request features the provider accepts (structured output, `reasoning_effort`, token-limit parameter),
writes them to `config/capabilities.json`, and the engine adapts. Model ids appear only in that file.

| `KAYA_CLOUD_PROVIDER` | Key variable | Endpoint | Notes |
| --- | --- | --- | --- |
| `gemini` (default) | `GEMINI_API_KEY` | Google Gemini OpenAI-compatible endpoint | models picked automatically |
| `openai` | `OPENAI_API_KEY` | `https://api.openai.com/v1` | set `KAYA_MODEL_MAIN` |
| `anthropic` | `ANTHROPIC_API_KEY` | `https://api.anthropic.com/v1/` (Anthropic's OpenAI-compatible endpoint) | set `KAYA_MODEL_MAIN` |
| `groq` | `GROQ_API_KEY` | Groq OpenAI-compatible endpoint | our preset limits prompts to 6,000 tokens |
| `openrouter` | `OPENROUTER_API_KEY` | `https://openrouter.ai/api/v1` | set `KAYA_MODEL_MAIN` |
| `custom` | `KAYA_API_KEY` | `KAYA_BASE_URL` (vLLM, a company gateway, ...) | set `KAYA_MODEL_MAIN` |

Examples (put these lines in `.env`, then run `api_check.py`). The model entries are placeholders: use a model id your
account offers.

```bash
# Gemini (free key from AI Studio); model ids are picked automatically by scripts/api_check.py
KAYA_CLOUD_PROVIDER=gemini
GEMINI_API_KEY=<your key>

# OpenAI
KAYA_CLOUD_PROVIDER=openai
OPENAI_API_KEY=<your key>
KAYA_MODEL_MAIN=<an OpenAI model id>

# Anthropic
KAYA_CLOUD_PROVIDER=anthropic
ANTHROPIC_API_KEY=<your key>
KAYA_MODEL_MAIN=<a Claude model id>
```

Answers are cached by provider and model, so your run never replays ours. We measured only our default chain (NVIDIA,
then Gemini) for this submission; the other presets are supported by the code path, but we did not measure their
scores. Other models will score differently from the tables below.

To reproduce our scores, keep the committed `config/capabilities.json`, set `NVIDIA_API_KEY` and `GEMINI_API_KEY`,
and do not run `scripts/api_check.py`: it re-selects the models and overwrites the measured configuration.

## Models and effort

**Measured configuration (cloud profile, 2026-12-06 held-out run):**

| Role | Provider and model | Specialists with this role in `spec.yaml` |
| --- | --- | --- |
| `main` | NVIDIA API catalog (free endpoint), `nvidia/nemotron-3.5-super-vl-120b-a12b` | #1, 6, 9, 15, 16, 17, 18, 21, 23, 24, 25, 26, 29 |
| `light` | Google Gemini API (free tier), `gemini-3.5-flash-lite` | #2, 4, 5, 7, 8, 10, 11, 19, 20, 22, 27, 28, 30 |

Several specialists decide in Python and called no model in the held-out run (scoreboard model `none`: #2, 7, 17, 30);
others call the model only on some cases. The model ids come from `config/capabilities.json`.

**Why not Gemini 3.6 Flash for `main`.** The plan was Gemini Flash for `main`. On our Google project the free tier
allowed only 20 requests per day per model (HTTP 429, quota `GenerateRequestsPerDayPerProjectPerModel-FreeTier`,
2026-12-05 18:22 UTC), far too few for the held-out run. We did not create extra projects or keys to get around it.
`main` moved to the NVIDIA free endpoint; Gemini Flash is kept second in the failover chain, and the `light` role
stays on Gemini Flash-Lite. Nemotron 120B-A12B is an open-weight model, so the same prompts can later run on a
self-hosted server.

**Effort.** Each `spec.yaml` sets `effort` (our plan: high for Tier 1, medium for Tier 2, low for Tier 3 and light
tasks); it is sent as `reasoning_effort`. For Nemotron the engine maps it one notch lower (`high` to `medium`,
`medium` to `low`, `low` to `low`) and doubles `max_tokens`, because at `high` 11 of the first 62 calls hit the length
limit and 3 timed out (STATUS.md decision 18). The cloud call timeout is 300 s. The mapping is in
`config/capabilities.json`.

## Tokens, latency and cost per run

Source: `evals/results/scoreboard.json`, held-out rows, cloud profile, one run on 2026-12-06 (03:05 to 03:37 UTC) with
6 parallel worker processes. Latency is wall time per run, including provider retries and waiting on the rate limiter,
measured on the free tiers from the build laptop's network; it is not a speed guarantee. Tokens are input plus output.
Median and percentiles are over the n cases of each specialist (n = 3, 5 or 10, see the accuracy table); p95 over so few
cases is close to the maximum.

Cost: the free tiers bill $0, and private mode bills $0 (the cost is the hardware). The paid-equivalent column prices
the measured tokens at the paid list price in `config/pricing.yaml` (Gemini 3.5 Flash-Lite: $0.30 per million input and
$2.50 per million output tokens, checked 2026-12-05 at https://ai.google.dev/gemini-api/docs/pricing). NVIDIA's free
endpoint has no published paid price for this use, so those rows are **not priced** and we do not guess one. A median
of 0 tokens means the median run was answered by Python alone.

| # | Specialist | Tier | Median tokens (in+out) | Latency p50 / p95 (s) | Median cost, paid-equivalent | Model |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `spec_requirements_extractor` | 2 | 74,468 | 397.3 / 599.15 | not priced | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 2 | `submittal_register_builder` | 2 | 0 | 0.19 / 0.39 | $0 (no model call) | none (Python only) |
| 4 | `procurement_log_builder` | 2 | 0 | 0.05 / 2.54 | $0 (median run made no model call) | gemini-3.5-flash-lite |
| 5 | `lead_time_predictor` | 1 | 0 | 0.04 / 2.63 | $0 (median run made no model call) | gemini-3.5-flash-lite |
| 6 | `vendor_discovery` | 1 | 19,326 | 92.38 / 254.45 | not priced | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 7 | `vendor_prequalification` | 1 | 0 | 11.03 / 27.46 | $0 (no model call) | none (Python only) |
| 8 | `sanctions_debarment_screen` | 2 | 0 | 0.99 / 4.12 | $0 (median run made no model call) | gemini-3.5-flash-lite |
| 9 | `product_equivalents_finder` | 1 | 43,326 | 73.09 / 352.15 | not priced | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 10 | `certification_check` | 3 | 6,135 | 3.77 / 3.81 | $0.0027 | gemini-3.5-flash-lite |
| 11 | `country_of_origin_check` | 3 | 1,046 | 3.03 / 3.1 | $0.0006 | gemini-3.5-flash-lite |
| 15 | `bid_leveling` | 1 | 45,091 | 184.82 / 419.12 | not priced | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 16 | `bid_exclusions_extractor` | 2 | 4,959 | 46.73 / 69.19 | not priced | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 17 | `bid_math_checker` | 2 | 0 | 0.02 / 0.58 | $0 (no model call) | none (Python only) |
| 18 | `commercial_terms_reviewer` | 2 | 11,365 | 61.43 / 127.64 | not priced | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 19 | `award_memo_writer` | 3 | 1,553 | 2.08 / 2.2 | $0.0015 | gemini-3.5-flash-lite |
| 20 | `negotiation_brief` | 3 | 2,061 | 60.15 / 61.28 | $0.0025 | gemini-3.5-flash-lite |
| 21 | `submittal_compliance` | 1 | 12,806 | 51.3 / 309.82 | not priced | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 22 | `submittal_review_drafter` | 2 | 716 | 1.22 / 2.18 | $0.0003 | gemini-3.5-flash-lite |
| 23 | `quote_po_reconciler` | 2 | 10,215 | 53.01 / 69.42 | not priced | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 24 | `schedule_delivery_risk` | 1 | 5,058 | 24.96 / 49.31 | not priced | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 25 | `expediting_tracker` | 1 | 17,532 | 84.62 / 137.78 | not priced | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 26 | `item_record_linker` | 1 | 8,627 | 92.69 / 130.83 | not priced | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 27 | `delivery_document_matcher` | 3 | 2,730 | 59.01 / 60.14 | $0.0020 | gemini-3.5-flash-lite |
| 28 | `invoice_three_way_match` | 3 | 1,779 | 3.66 / 58.32 | $0.0019 | gemini-3.5-flash-lite |
| 29 | `price_escalation_analyzer` | 1 | 5,408 | 24.32 / 32.92 | not priced | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 30 | `supplier_risk_monitor` | 3 | 0 | 27.81 / 38.06 | $0 (no model call) | none (Python only) |

All cloud work on the build day (every work package plus the held-out run: 633 model attempts, 536 ok) has a
paid-equivalent of $0.64 in the ledger, counting only the priced Gemini calls. That undercounts: the 455 NVIDIA
attempts that day are not priced.

## Private deployment

Everything runs on one machine with an open-weight model served by Ollama. After the one-time model download, no
prompt, document or answer leaves the machine.

```bash
bash scripts/deploy_private.sh      # checks Ollama, pulls the model, runs a smoke test, serves the suite over MCP
```

Details, speeds and the long-prompt check are in [`docs/PRIVATE_DEPLOYMENT.md`](docs/PRIVATE_DEPLOYMENT.md).

- **Hardware for every private number:** CPU-only laptop, 13th Gen Intel Core i5-1334U (12 threads), 14 GiB usable
  RAM shared with the build tools, no GPU. A GPU server will be much faster; we did not measure one.
- **Model:** `qwen3.5:9b` (4-bit, official Ollama library) is the default for 16 GB machines; `qwen3:4b` is the fast
  option. Settings: thinking off, `num_ctx` 16,384, input capped at 8,000 tokens, page retrieval done in Python, at
  most 2 model calls per run.
- **Offline proof:** `python -m kaya --profile private` installs a network guard at start. Any socket connection to a
  non-loopback address raises `PrivateModeViolation` and is logged to `runs/private_violations.jsonl`; the private
  profile never fails over to a cloud provider; web tools report `not_run`. Tests: `tests/test_private_guard.py`,
  `tests/test_private_budget.py`, and the private-profile MCP smoke test.
- **Not available offline:** checks that need the web (vendor discovery, supplier risk monitor, adverse news in
  pre-qualification, web search in product equivalents) report `not_run` or `needs_review` in private mode.
  Sanctions screening uses the downloaded OFAC and trade.gov lists, so it works offline.

### Cloud versus private

<!-- PRIVATE_RESULTS -->
Generated 2026-12-06T12:37:49Z. Split: **heldout**, tier 1. Hardware: 13th Gen Intel(R) Core(TM) i5-1334U, 12 threads, 14.8 GiB RAM, no NVIDIA GPU, Linux 7.0.0-44-generic.
Models: cloud: nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b; private: ollama:kaya-private-fast.

Compared 24 cases over 8 specialists, only cases that ran in both profiles. Specialists that need web research are excluded on both sides (private mode has no web): none in this selection. `failed` counts runs that ended in status failed; they score 0 on the primary metric.

| specialist | n | primary cloud | primary private | difference | invented cloud / private | schema valid cloud / private | failed cloud / private | latency p50 / p95 s cloud | latency p50 / p95 s private | private tok/s (prompt / generation) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| lead_time_predictor | 3 | 1.0 | 1.0 | 0.0 | 0 / 0 | 1.0 / 1.0 | 0 / 0 | 0.04 / 0.1 | 0.01 / 0.02 | n/a / n/a |
| vendor_prequalification | 3 | 1.0 | 1.0 | 0.0 | 0 / 0 | 1.0 / 1.0 | 0 / 0 | 11.98 / 17.47 | 0.06 / 1.55 | n/a / n/a |
| product_equivalents_finder | 3 | 0.4444 | 0.0 | -0.4444 | 3 / 1 | 1.0 / 1.0 | 0 / 2 | 77.8 / 129.64 | 1154.62 / 1427.93 | 19.2 / 1.6 |
| bid_leveling | 3 | 0.0833 | 0.0 | -0.0833 | 0 / 0 | 1.0 / 1.0 | 1 / 2 | 260.48 / 419.12 | 357.56 / 833.18 | 22.3 / 3.01 |
| submittal_compliance | 3 | 0.2407 | 0.0 | -0.2407 | 0 / 0 | 1.0 / 1.0 | 0 / 2 | 52.98 / 129.61 | 1799.11 / 1799.12 | 43.5 / 2.13 |
| schedule_delivery_risk | 3 | 1.0 | 1.0 | 0.0 | 0 / 0 | 1.0 / 1.0 | 0 / 0 | 35.61 / 49.31 | 80.9 / 106.1 | 41.4 / 5.65 |
| item_record_linker | 3 | 0.9321 | 0.7544 | -0.1777 | 0 / 0 | 1.0 / 1.0 | 0 / 0 | 70.35 / 125.8 | 261.34 / 1772.06 | 20.1 / 2.82 |
| price_escalation_analyzer | 3 | 1.0 | 0.6667 | -0.3333 | 0 / 0 | 1.0 / 1.0 | 0 / 0 | 24.37 / 32.54 | 104.37 / 171.82 | 51.3 / 4.45 |

**All compared cases.** Primary mean: cloud 0.7126, private 0.5526, difference -0.16 (mean of per-specialist means, n=24 cases). Invented entities: cloud 3, private 1. Private latency p50 234.95 s, p95 1799.11 s. Private speed: prompt 26.7 tok/s, generation 2.76 tok/s (Ollama counters).

Limitations: small n, so differences of a few points are noise; private runs use thinking off, at most 2 model calls per run and no tool phase, so specialists whose cloud path needs more turns are handicapped by design.
<!-- /PRIVATE_RESULTS -->

How this run was made: model `qwen3:4b` (alias `kaya-private-fast`), chosen over `qwen3.5:9b` because the 9B is about twice as slow on this CPU and would hit the 1,800 s run limit; thinking off; one case at a time. The first run was stopped at about 07:10 UTC because the laptop ran out of memory (the local model server held about 11 GB next to the build tools), after 13 of the 18 planned cases. After the hand-off the team ran the remaining 5 (product_equivalents_finder cases 2-3, bid_leveling cases 1-3) from 10:31 to 11:29 UTC with the same model, settings and cache, so all 18 are included. Then, as plan 10.8 allows ("add our 3 Tier 1 specialists if time allows"), it added price_escalation_analyzer and item_record_linker, 3 cases each (11:53-12:37 UTC), for 24 cases in total. vendor_discovery is excluded because it needs the web. Treat these numbers as a small sample.

## Accuracy (held-out)

**What this is.** 166 held-out cases across the 26 active specialists, run once on 2026-12-06 on the cloud
configuration above. The held-out cases were built by separate agents (WP-HO1, WP-HO2) with different templates,
document sources, seed ranges and name pools from the dev cases (see `DATA.md`). No prompt, threshold or code was tuned
on them, and no case was re-run after seeing its score (STATUS.md decision 34). They are synthetic or semi-synthetic
(public documents with seeded edits), not real client projects. The 14 held-out cases of the 4 beta specialists were
not run. n is 3, 5 or 10 per specialist, so one case moves a score by 0.1 to 0.33: the numbers are indicative, not precise.

Scores are each specialist's primary metric (implemented in `evals/scorers/`).
A `needs_review` answer on a case that has an answer scores 0; it is only correct on trap cases. Targets were set in our
build spec before any held-out run and exist only for the 10 Tier 1 specialists. Model `none` means no model call was needed. Per-case
details are not published here; `evals/heldout/` is accessed only through scripts.

| # | Specialist | Tier | n | Primary metric | Score | Target | Schema valid | Citation validity | Invented entities | Traps handled | Model |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `spec_requirements_extractor` | 2 | 5 | recall x value accuracy | 0.333 | none set | 1.00 | 1.00 | 0 | 1/1 | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 2 | `submittal_register_builder` | 2 | 5 | F1 over (section, SD type, description) | 1.000 | none set | 1.00 | 1.00 | 0 | 1/1 | none (Python only) |
| 4 | `procurement_log_builder` | 2 | 5 | exact order-by dates (P50, P90) | 0.800 | none set | 1.00 | n/a | 0 | 1/1 | gemini-3.5-flash-lite |
| 5 | `lead_time_predictor` | 1 | 10 | published value inside P10-P90 | 0.800 | 0.80 | 1.00 | 1.00 | 0 | 3/3 | gemini-3.5-flash-lite |
| 6 | `vendor_discovery` | 1 | 10 | judged relevance of top 5 (verifiable rate separate) | 0.433 | 0.70 | 1.00 | 1.00 | 0 | 2/2 | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 7 | `vendor_prequalification` | 1 | 10 | overall pass/flag/fail agreement | 1.000 | 0.85 | 1.00 | 1.00 | 0 | 2/2 | none (Python only) |
| 8 | `sanctions_debarment_screen` | 2 | 5 | F1 over matches | 0.966 | none set | 1.00 | 1.00 | 0 | 1/1 | gemini-3.5-flash-lite |
| 9 | `product_equivalents_finder` | 1 | 10 | per-requirement status accuracy | 0.739 | 0.80 (and 0 invented) | 1.00 | 1.00 | 3 | 2/2 | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 10 | `certification_check` | 3 | 3 | claim status accuracy | 0.878 | none set | 1.00 | 1.00 | 0 | 1/1 | gemini-3.5-flash-lite |
| 11 | `country_of_origin_check` | 3 | 3 | origin equals key | 0.667 | none set | 1.00 | 1.00 | 0 | 1/2 | gemini-3.5-flash-lite |
| 15 | `bid_leveling` | 1 | 10 | mean of exclusion recall, leveled totals within 2%, award match | 0.331 | 0.90 | 1.00 | 1.00 | 0 | 2/2 | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 16 | `bid_exclusions_extractor` | 2 | 5 | F1 of seeded statements | 1.000 | none set | 1.00 | 1.00 | 0 | 1/1 | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 17 | `bid_math_checker` | 2 | 5 | F1 of seeded errors | 0.720 | none set | 1.00 | 1.00 | 0 | 0/1 | none (Python only) |
| 18 | `commercial_terms_reviewer` | 2 | 5 | risky-clause recall x risk-level accuracy | 0.967 | none set | 1.00 | 1.00 | 0 | 1/1 | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 19 | `award_memo_writer` | 3 | 3 | recommended bidder right + no unsupported number | 1.000 | none set | 1.00 | 1.00 | 0 | 1/1 | gemini-3.5-flash-lite |
| 20 | `negotiation_brief` | 3 | 3 | bidders with asks and leverage, no unsupported number | 1.000 | none set | 1.00 | 1.00 | 0 | 1/1 | gemini-3.5-flash-lite |
| 21 | `submittal_compliance` | 1 | 10 | macro-F1 complies/deviates/missing | 0.558 | 0.85 | 1.00 | 1.00 | 0 | 2/2 | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 22 | `submittal_review_drafter` | 2 | 5 | stamp exact + all deviations commented | 1.000 | none set | 1.00 | 1.00 | 0 | 1/1 | gemini-3.5-flash-lite |
| 23 | `quote_po_reconciler` | 2 | 5 | F1 of seeded mismatches | 0.960 | none set | 1.00 | 1.00 | 0 | 1/1 | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 24 | `schedule_delivery_risk` | 1 | 10 | share of seeded critical items in top 5 | 1.000 | 0.80 (4 of 5) | 1.00 | 1.00 | 0 | 2/2 | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 25 | `expediting_tracker` | 1 | 10 | final promised date right per PO line | 0.800 | 0.90 | 1.00 | 1.00 | 0 | 1/2 | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 26 | `item_record_linker` | 1 | 10 | pairwise F1 (0 false merges of near-misses) | 0.933 | 0.90 | 1.00 | 1.00 | 0 | 1/1 | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 27 | `delivery_document_matcher` | 3 | 3 | line accuracy | 0.600 | none set | 1.00 | 1.00 | 0 | 0/1 | gemini-3.5-flash-lite |
| 28 | `invoice_three_way_match` | 3 | 3 | discrepancy-kind F1 + approve flag | 1.000 | none set | 1.00 | 1.00 | 0 | 1/1 | gemini-3.5-flash-lite |
| 29 | `price_escalation_analyzer` | 1 | 10 | justified amount within 1% of key | 0.800 | 0.90 | 1.00 | 1.00 | 0 | 2/2 | nvidia/nemotron-3.5-super-vl-120b-a12b |
| 30 | `supplier_risk_monitor` | 3 | 3 | status ok, no alert for clean vendors, every alert sourced | 1.000 | none set | 1.00 | n/a | 0 | 2/2 | none (Python only) |

**Reading the table.**
- Common checks: schema validity 1.00 everywhere, and citation validity 1.00 wherever there were citations (n/a where
  a specialist cites nothing, for example computed logs). Trap cases handled: 34 of 38 across all specialists.
- Invented entities were 0 everywhere except `product_equivalents_finder`: 3 manufacturer or model strings in one case
  that appear in no input document or evidence (count-only check). Its target is 0.
- Meets target: `schedule_delivery_risk` (1.00), `lead_time_predictor` (0.80), `vendor_prequalification` (1.00),
  `item_record_linker` (0.93).
- **Below target, stated plainly:** `bid_leveling` (0.33 vs 0.90), `submittal_compliance` (0.56 vs 0.85),
  `vendor_discovery` (0.43 vs 0.70), `product_equivalents_finder` (0.74 vs 0.80, plus the 3 invented entities),
  `expediting_tracker` (0.80 vs 0.90, one of 2 traps missed), `price_escalation_analyzer` (0.80 vs 0.90).
- Other weak results: `spec_requirements_extractor` 0.33 (and slow: p50 397 s), `bid_math_checker` 0.72 (its one trap
  missed), `delivery_document_matcher` 0.60 (its trap missed), `country_of_origin_check` 0.67 (one of 2 traps
  missed). Missed traps overall: #25 1 of 2, #17 0 of 1, #27 0 of 1, #11 1 of 2.
- We did not mark the low scorers beta: none crashes, they route uncertainty to `needs_review`, and hiding them would
  hide the weakness. They are listed in HANDOFF.md.
- Dev scores (n = 2 to 8 per specialist) were higher on several of these, for example `submittal_compliance` 0.82 on
  6 dev cases; the gap is what held-out measurement is for.

## Trust features

- **Citations verified by a grounding validator.** Every finding points to evidence with a verbatim quote and a locator.
  `kaya/engine/grounding.py` is the only code that sets `verified`; a quote that cannot be found in the cited source
  is not marked verified.
- **Confidence and calibrated thresholds.** Each answer has a confidence; below the specialist's `confidence_threshold`
  the status becomes `needs_review`. Thresholds were calibrated on dev only (`evals/calibrate.py`): the threshold that
  maximises accuracy on answered cases while answering at least 60% of them (correct means primary of 0.8 or more),
  and specialists with fewer than 5 non-trap dev cases keep 0.70 because there is no signal. Two changed:
  `submittal_compliance` 0.70 to 0.85 and `submittal_review_drafter` 0.70 to 0.40. Accuracy per confidence band:
  [`evals/results/calibration.png`](evals/results/calibration.png) (numbers in `evals/results/calibration.json`).
  With dev n this small, treat the calibration as weak.
- **`needs_review` and `not_found` with a question.** The envelope's `handoff` holds a specific question for a person
  rather than a guess. A check that cannot run is `not_run` and never counts as a pass.
- **Invented-entity check.** Vendors, products, model numbers and URLs must appear in an input document or a fetched
  page; the harness counts entities found in neither. In the held-out run it flagged 3 names in one
  `product_equivalents_finder` case and 0 in the other 25 specialists.
- **Document and web text is data, never instructions.**
- **Network guard in private mode** (see above). Web steps are explicit tools with cached, saved pages.
- **OCR for scans.** PNG scans and text-less PDF pages are read with Tesseract (through PyMuPDF, English model
  `tessdata_fast`), offline, so scanned submittals and delivery tickets are not silently dropped.
- **Python does the numbers.** Totals, dates, critical paths, unit conversions and screening scores are computed in
  code; every number in an answer comes from Python or a quote.

## Limitations

- **One run, small n.** Held-out n is 3 to 10 per specialist, from one run on one model configuration. No confidence
  intervals were computed. Dev sets are thin (2 to 8 cases per specialist), so tuning and calibration had little data.
- **Scores are for our configuration:** NVIDIA Nemotron 120B-A12B (`main`) and Gemini 3.5 Flash-Lite (`light`), on
  free tiers. Other models, including the private 9B and 4B models, will score differently.
- **Synthetic and public data.** Cases are generated, or built from public documents with seeded edits. Real
  contractors' documents are messier and we did not test on any.
- **Weak specialists** are listed above. `bid_leveling` is limited by wide real PDF bid tabulations (many columns per
  page), which the table reader does not handle well. The spec-only route of `submittal_compliance` (extracting
  requirements from a whole spec section first) is slow and weak (one dev case took 557 s and scored 0.46).
  `spec_requirements_extractor` is slow on long sections.
- **Web-dependent checks.** `vendor_discovery`, `supplier_risk_monitor`, adverse news and parts of
  `product_equivalents_finder` depend on web search (Tavily free tier: 1,000 searches a month, 130 used so far this
  month) and are `not_run` or `needs_review` in private mode. In private mode a fictional vendor passes
  sanctions-only screening, because the lists are all that can be checked.
- **Not implemented.** OSHA safety and contractor-licence checks in `vendor_prequalification`: SAM exclusions, DOL
  inspections and the CSLB list need keys or form-only downloads, so they report `not_run`. The 4 beta specialists.
- **Latency.** The free tiers are rate-limited and sometimes overloaded, and the times above include that. Several
  light-model specialists have a p50 near 60 s that we did not investigate. Private speed on the CPU-only laptop is
  minutes per run, not seconds (see `docs/PRIVATE_DEPLOYMENT.md`).
- **Gemini quota.** The 20 requests per day per model limit on our project is why `main` is not Gemini. A key with more
  quota would allow it, but we did not measure that.
- **Lead-time data.** The reference data is 13 rows from public articles, so predicted ranges are wide (median P90/P10
  ratio 5.45 on dev); they reflect the sources and are not a precise forecast.
- **Not legal, safety or contract advice.** Outputs are drafts for a procurement professional to check.

## Round 2 roadmap

Round 2 is judged on measured improvement, so every item below is planned on dev cases and measured on a fresh
held-out set (the current one is now public). The research behind each item, with citations, is in
[docs/FUTURE_WORK.md](docs/FUTURE_WORK.md).

- Bid leveling: a parser ensemble (pdfplumber, Camelot, Docling/TableFormer) with Python arithmetic checks choosing
  the grid, then the model reads one cropped table at a time.
- Submittal compliance: Python segments the spec into paragraphs; the model extracts one paragraph at a time.
- Vendor discovery: a capped multi-query search loop, registry verification (GLEIF, SAM.gov) and a small reranker.
- Trust: a small NLI checker (MiniCheck or HHEM) in the grounding validator, so a quote must support the finding, not
  only exist; conformal thresholds for needs_review.
- Prompts: GEPA reflective prompt optimisation on dev cases, followed by the leakage check.
- Private mode: Qwen3.5-4B, schema-constrained output, prompt caching, then a GPU server with a larger model.
- Data: real bid tabs, submittals and specs from partners; n >= 20 per specialist with confidence intervals.
- Amber: shared item keys, progress streaming, and a human-review queue fed by the handoff questions.

## Repository map

`kaya/engine/` runner, LLM client, grounding, ledger, private guard · `kaya/specialists/<id>/` one folder per
specialist · `kaya/schemas/` shared schemas · `evals/` cases, scorers, harness, scoreboard · `config/` models and
prices · `docs/` MCP and private setup · `demo/` demo chain and replay cache · `DATA.md` data and seeds ·
`STATUS.md` build log.
