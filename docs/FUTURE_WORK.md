# Future work: improving the Tier 1 specialists in Round 2

Round 2 is judged on the same criteria as Round 1, with extra weight on how much the agents improve. This document is
our plan for that improvement. For each Tier 1 specialist it gives the measured starting point, the cause we found,
techniques from recent research and open-source models that address it, the exact change to our pipeline, and how we
will measure the result.

**Status of every item: planned, not measured.** On 2026-12-06 we opened each paper, model card and tool cited here on
its arXiv, venue, GitHub or Hugging Face page. Numbers quoted from them are the authors' numbers on their own
benchmarks. None of these techniques has been tried on our specialists yet, so every expected effect is a prediction.

## 1. Where we start

These are held-out scores from one cloud run on 2026-12-06 (NVIDIA Nemotron 3.5 Super 120B-A12B as `main`, Gemini 3.5
Flash-Lite as `light`), with n = 10 cases per Tier 1 specialist. Dev scores are much higher, and that gap is the main
finding: the specialists fit the dev templates and generalise poorly to new document layouts.

| Specialist | Held-out | Target | Dev (source) | Cause found on dev or in the code |
| --- | --- | --- | --- | --- |
| `bid_leveling` | 0.33 | 0.90 | 1.00, n=5 (STATUS.md, at merge) | Wide real PDF bid tabulations (many bidder columns per page) parse only when pdfplumber detects the table. Exclusion recall is weak. |
| `vendor_discovery` | 0.43 | 0.70 | not recorded | One fixed search, so relevance depends on live search quality. |
| `submittal_compliance` | 0.56 | 0.85 | 0.82, n=6 (scoreboard) | When no requirement list is given, requirements are extracted from the whole spec section first: slow (557 s on one dev case) and weak. |
| `product_equivalents_finder` | 0.74 | 0.80, with 0 invented | 1.00, n=6 (STATUS.md) | Errors in the per-requirement status. The invented-entity check flagged 3 names in one case (see section 3.4). |
| `expediting_tracker` | 0.80 | 0.90 | 1.00 (STATUS.md) | Missed 1 of 2 trap cases (revised or superseded promises). |
| `price_escalation_analyzer` | 0.80 | 0.90 | 1.00, n=7 (STATUS.md) | Clause shapes outside the fixed extraction schema. Private model 0.67 vs cloud 1.00 on 3 cases. |
| `lead_time_predictor` | 0.80 | 0.80 (met) | | Intervals are wide (median P90/P10 = 5.45) because the reference table has 13 rows. |
| `item_record_linker` | 0.93 | 0.90 (met) | | Private model 0.75 vs cloud 0.93 on 3 cases. |
| `schedule_delivery_risk` | 1.00 | 0.80 (met) | | Keep as is; regression tests only. |
| `vendor_prequalification` | 1.00 | 0.85 (met) | | The OSHA, licence and SAM checks report `not_run`; they need keys or form downloads. |

## 2. How we will measure Round 2

- **A fresh held-out set.** The Round 1 held-out cases are now public in this repository, so any score on them after
  Round 1 would be contaminated. A separate generator with new templates, sources and name pools builds held-out v2. It
  is run once, at the end.
- **More cases.**
  - At least 20 per Tier 1 specialist in both dev and held-out sets, with bootstrap confidence intervals and paired
    per-case comparisons (at n = 10, one case moves a score by 0.1).
  - The dev set gets real public documents with layouts we have not used yet. The dev-to-held-out gap is the thing to
    close.
- **One change at a time**, measured before and after on dev. The leakage check (`evals/leakage_check.py`) runs after
  every automatic prompt rewrite, because an optimiser can copy names or numbers from cases into prompts.
- **The same harness metrics:** primary score, schema validity, citation validity, invented entities, traps handled,
  tokens, latency and cost per run.

## 3. Plans by specialist

### 3.1 `bid_leveling` (0.33 → target 0.90)

We found no peer-reviewed paper on bid leveling with LLMs. The research that applies is about getting tables out of
PDFs reliably, which is where this specialist fails.

1. **A parser ensemble, arbitrated by arithmetic.**
   - Adhikari et al. compared 10 PDF parsers and found the best one depends on the document type; Camelot did best on
     tender documents ([A Comparative Study of PDF Parsing Tools Across Diverse Document Categories, 2024,
     arXiv 2410.09871](https://arxiv.org/abs/2410.09871)).
   - Docling (MIT licence) adds layout analysis and the TableFormer table-structure model, and runs on commodity
     hardware ([Docling Technical Report, Auer et al., 2024, arXiv 2408.09869](https://arxiv.org/abs/2408.09869);
     [code](https://github.com/docling-project/docling)).

   *Change:* run pdfplumber, Camelot (lattice and stream) and Docling on each bid-tab page. Python keeps the grid that
   passes the checks: line items sum to each bidder's stated total, and the bidder count is the same on every page. No
   model calls; works on CPU.
2. **Crop, then read.**
   - PubTables-v2 shows frontier models far ahead of small ones on full-page, multi-page table extraction (+0.354
     GriTS_Con). On cropped single tables, targeted small models close or reverse that gap
     ([PubTables-v2, Smock et al., arXiv 2512.10888](https://arxiv.org/abs/2512.10888)).
   - For borderless or scanned pages, Granite-Docling-258M (Apache-2.0) is small enough to try on CPU. Its model card
     reports TEDS 0.97 for table structure on FinTabNet
     ([model card](https://huggingface.co/ibm-granite/granite-docling-258M)).

   *Change:* detect and crop each table, stitch tables that continue across pages in Python, and give the model one
   table at a time.
3. **Higher exclusion recall.** Models miss facts in the middle of long contexts ([Lost in the Middle, Liu et al.,
   TACL, arXiv 2307.03172](https://arxiv.org/abs/2307.03172)). Google's LangExtract (Apache-2.0) uses chunked,
   multi-pass extraction mapped to exact character offsets ([code](https://github.com/google/langextract)).

   *Change:* extract exclusions page by page in two passes, merge them, and pass the offsets to the grounding
   validator.

*Measure:* the share of real wide bid tabs parsed correctly, the leveled-total accuracy and the exclusion recall.

### 3.2 `submittal_compliance` (0.56 → target 0.85)

1. **Segment the spec in Python and extract one paragraph at a time.** The Submittals Agent uses rule-based CSI
   MasterFormat segmentation and gives the LLM only bounded extraction; it reached 94.3% F1 on 20 real specs
   ([Seelam et al., FLAIRS-39, 2026, doi 10.32473/flairs.39.1.141827](https://doi.org/10.32473/flairs.39.1.141827)).

   *Change:* Python splits the section into PART 1/2/3, articles and paragraphs, and the model extracts one paragraph
   at a time into the frozen requirement schema. This targets the slow, weak spec-only route, and short prompts suit
   the private model.
2. **Send only requirement sentences.** P2T first detects the spans that state obligations, then runs schema-guarded
   extraction with deterministic checks ([Executable Governance for AI, Datla et al., arXiv
   2512.04408](https://arxiv.org/abs/2512.04408)).

   *Change:* a cheap Python gate (modal verbs, comparators, units, references to standards) decides which sentences
   reach the model. The schema gains fields for conditions and exceptions ("or equal", "unless").
3. **Check that the quote supports the verdict.** MiniCheck-FT5 (770M parameters, Apache-2.0) matches GPT-4 on
   grounding fact-checks at 400 times lower cost ([MiniCheck, Tang et al., EMNLP 2024, arXiv
   2404.10774](https://arxiv.org/abs/2404.10774)).

   *Change:* a requirement stays `complies` only if the checker finds that the submittal quote supports it; otherwise
   it becomes `missing` or `needs_review`. This targets the complies-versus-missing confusion that lowers macro-F1.
4. **Retrieve pages for each requirement** instead of reading whole documents. Self-Route lets the model choose
   between retrieval and long context for each query ([Li et al., EMNLP 2024 Industry, arXiv
   2407.16833](https://arxiv.org/abs/2407.16833)). For image-heavy data sheets, ColPali retrieves page images directly
   ([Faysse et al., ICLR 2025, arXiv 2407.01449](https://arxiv.org/abs/2407.01449)).
5. **Private profile:** a small encoder that tags property, comparator, value and unit, with the LLM only for
   low-confidence sentences. Evidence: [Nahri et al., arXiv 2508.13833](https://arxiv.org/abs/2508.13833) (over 90%
   entity F1 on French specifications) and the CODE-ACCORD dataset ([Hettiarachchi et al., Scientific Data, arXiv
   2403.02231](https://arxiv.org/abs/2403.02231)). Expect some loss on US specs.

*Measure:* macro-F1 over complies, deviates and missing, plus spec-only latency.

### 3.3 `vendor_discovery` (0.43 → target 0.70)

1. **A capped multi-query search loop.** Models that write their own follow-up queries beat fixed retrieval: Search-R1
   reports +41% over RAG baselines with Qwen2.5-7B ([Jin et al., 2025, arXiv
   2503.09516](https://arxiv.org/abs/2503.09516)). See also ReSearch ([Chen et al., NeurIPS 2025, arXiv
   2503.19470](https://arxiv.org/abs/2503.19470)) and WebThinker ([Li et al., NeurIPS 2025, arXiv
   2504.21776](https://arxiv.org/abs/2504.21776)).

   *Change:* about 3 queries instead of 1. After each set of results, the model writes the next query (trade synonyms,
   region, scope terms), and Python enforces the cap and the cache (Tavily allows 1,000 searches a month).
2. **Corroboration.** DeepResearcher reports that cross-checking across sources emerges in agents trained on the live
   web ([Zheng et al., 2025, arXiv 2504.03160](https://arxiv.org/abs/2504.03160)).

   *Change:* a vendor counts as verified only if at least 2 independent domains name its trade and region; Python
   counts the domains, and anything less is `needs_review`.
3. **Registry verification**, independent of search quality.
   - The [GLEIF API](https://www.gleif.org/en/lei-data/gleif-api) is free, its data is CC0, and its Golden Copy files
     also work offline.
   - The [SAM.gov Entity API](https://open.gsa.gov/api/entity-api/) can filter by NAICS code and state. It needs a key
     and allows 10 requests a day for non-federal users without a role.

   *Change:* resolve each candidate to a registry record and cite the registry entry as the locator. Registries list
   only entities that hold an LEI or are registered with SAM.gov.
4. **Reranking** with Qwen3-Reranker 0.6B (Apache-2.0) ([Qwen3 Embedding, Zhang et al., 2025, arXiv
   2506.05176](https://arxiv.org/abs/2506.05176)), in place of LLM ordering.

*Measure:* the judged relevance of the top 5 and the verifiable rate.

### 3.4 `product_equivalents_finder` (0.74 → target 0.80, with 0 invented)

1. **Attribute descriptions and examples** in each per-requirement prompt. Detailed attribute descriptions plus
   examples gave the best extraction F1 ([Brinkmann et al., ADBIS 2024, arXiv
   2403.02130](https://arxiv.org/abs/2403.02130); [ExtractGPT, arXiv 2310.12537](https://arxiv.org/abs/2310.12537)).
2. **No self-critique loop.** Self-refinement gave no meaningful gain at extra cost for attribute extraction
   ([Brinkmann and Bizer, 2025, arXiv 2501.01237](https://arxiv.org/abs/2501.01237)); we spend the quota on examples
   instead.
3. **Structure-aware retrieval and attribute aliases.** D2S-FLOW reached F1 0.92 on component data sheets with 38%
   fewer tokens ([Chen et al., 2025, arXiv 2502.16540](https://arxiv.org/abs/2502.16540)).

   *Change:* find the section or table that holds each attribute (from Docling's headings and tables) and map name
   variants ("rated output", "standby kW") to one name before comparing.
4. **"Same product and variant?" check** before comparing attributes, so a sibling model's data sheet cannot produce
   `meets` ([Peeters et al., EDBT 2025, arXiv 2310.11244](https://arxiv.org/abs/2310.11244)).
5. **Units with [Pint](https://github.com/hgrecco/pint)** (BSD licence). A dimension mismatch returns `unknown`.
6. **Make the two invented-entity checks agree.**
   - When a data sheet prints no manufacturer, the code writes the placeholder "not stated in source", and the harness
     counts that string as an invented name. A unit test confirmed this. Whether it explains the 3 flagged names needs
     the per-case output.
   - *Change:* write `null` instead of a placeholder, and have the grounding validator check every name-like field in
     the result, not only `Finding.entities`.

*Measure:* per-requirement status accuracy and invented entities, which must be 0.

### 3.5 `expediting_tracker` (0.80 → target 0.90)

1. **Revisions and withdrawals as first-class events.** LongMemEval tests knowledge updates and temporal reasoning in
   long chats and finds a 30% accuracy drop over long interactions ([Wu et al., ICLR 2025, arXiv
   2410.10813](https://arxiv.org/abs/2410.10813)).

   *Change:* our pipeline already logs one event per message and replays the log in Python. The extraction step gains
   explicit fields for "revises" and "withdraws" (with quotes), and Python keeps the latest promise still standing per
   PO line. New dev traps follow LongMemEval's knowledge-update question types.
2. **Timeline, then reflection.** TISER builds a timeline and reflects on it, letting smaller open models beat larger
   ones on temporal tasks ([Bazaga et al., ACL 2025, arXiv 2504.05258](https://arxiv.org/abs/2504.05258)). For the
   private model, give it an event list already sorted by Python ([Narrative-of-Thought, Zhang et al., Findings of
   EMNLP 2024, arXiv 2410.05558](https://arxiv.org/abs/2410.05558)).
3. **Order-shuffled dev variants**, following [Test of Time (Fatemi et al., 2024, arXiv
   2406.09170)](https://arxiv.org/abs/2406.09170), so the result cannot depend on message order.

### 3.6 `price_escalation_analyzer` (0.80 → target 0.90)

1. **Check preconditions with evidence spans before computing.** ContractNLI labels each hypothesis about a contract
   as entailed, contradicted or not mentioned, with evidence spans ([Koreeda et al., Findings of EMNLP 2021, arXiv
   2110.01799](https://arxiv.org/abs/2110.01799)).

   *Change:* the model first classifies fixed preconditions, each with a quoted span:
   - the clause covers this item;
   - a threshold applies;
   - a cap applies;
   - the adjustment works in both directions.

   "Not mentioned" or an exception sends the case to `needs_review`.
2. **The clause as a small program.** Program of Thoughts gains about 12% over chain-of-thought on numerical and
   financial QA by having an interpreter run the reasoning ([Chen et al., TMLR 2023, arXiv
   2211.12588](https://arxiv.org/abs/2211.12588); also [PAL, Gao et al., arXiv
   2211.10435](https://arxiv.org/abs/2211.10435)).

   *Change:* the model writes the clause as an expression over named, quoted terms; a restricted Python evaluator runs
   it on BLS index values. This covers clause shapes the fixed schema misses.
3. **Choose the prompting style per model** using DocMath-Eval as a leak-free external test ([Zhao et al., ACL 2024,
   arXiv 2311.09805](https://arxiv.org/abs/2311.09805)).

### 3.7 `lead_time_predictor` (target met; make the intervals honest, then narrower)

1. **Jackknife+ intervals**, with coverage guarantees for exchangeable data, using all 13 rows ([Barber et al., arXiv
   1905.02928](https://arxiv.org/abs/1905.02928)). This makes the interval honest, not narrower.
2. **A small-data model with features** (equipment class, rating, region, order quarter): TabPFN predicts in a single
   forward pass and runs on CPU ([code and licence terms](https://github.com/PriorLabs/TabPFN); the v2 weights are
   Apache 2.0 with attribution, and v2.5 and later are non-commercial).
3. **Grow the table with cited rows.** Use retrieval as in [Halawi et al., 2024, arXiv
   2402.18563](https://arxiv.org/abs/2402.18563) to find published lead times. Python parses the numbers from the
   quotes; the model never forecasts them.

### 3.8 `item_record_linker` (target met; protect it, raise the private score)

1. **Select instead of pairwise.** Choosing among candidates beat pairwise matching across 8 datasets and 10 LLMs
   ([Match, Compare, or Select?, Wang et al., COLING 2025, arXiv 2405.16884](https://arxiv.org/abs/2405.16884)).

   *Change:* for each anchor record, the model picks at most one candidate from its block, and Python enforces
   one-to-one links.
2. **Probabilistic linkage first.** [Splink](https://github.com/moj-analytical-services/splink) (MIT licence) uses
   Fellegi-Sunter match weights and blocking. The model sees only the uncertain middle band, and a hard rule keeps
   records with different model-number cores apart.
3. **Private profile:** a small zero-shot matcher, which reports results within 4.4% of a GPT-4-based matcher at
   3,899 times lower cost ([AnyMatch, Zhang et al., arXiv 2409.04073](https://arxiv.org/abs/2409.04073)).

## 4. Across all specialists

1. **An NLI support check in the grounding validator.** Today fuzzy matching shows that a quote exists. It does not
   show that the quote supports the finding.
   - *Change:* add a small CPU checker: [HHEM-2.1-Open](https://huggingface.co/vectara/hallucination_evaluation_model)
     (Apache-2.0; its card states under 600 MB RAM and about 1.5 s for a 2k-token input on a modern x86 CPU) or
     MiniCheck-FT5 (above). Its support score becomes another term in confidence = min(...). It works the same in
     private mode and uses no LLM quota.
   - *Measure:* we add ALCE-style citation recall and precision to the harness ([Gao et al., EMNLP 2023, arXiv
     2305.14627](https://arxiv.org/abs/2305.14627)).
2. **Calibrated abstention.**
   - Models that state their own confidence tend to be overconfident ([Xiong et al., ICLR 2024, arXiv
     2306.13063](https://arxiv.org/abs/2306.13063)).
   - Agreement across samples is a better signal ([semantic entropy, Farquhar et al., Nature 630, 2024,
     doi 10.1038/s41586-024-07421-0](https://doi.org/10.1038/s41586-024-07421-0)). It costs about 10 times one answer,
     so it is cloud-only.
   - Conformal methods set the `needs_review` threshold for a chosen error rate ([Mohri and Hashimoto, arXiv
     2402.10978](https://arxiv.org/abs/2402.10978); [Abbasi Yadkori et al., arXiv
     2405.01563](https://arxiv.org/abs/2405.01563)). This needs a larger calibration set than the current dev set.
3. **Prompt optimisation on small dev sets.**
   - GEPA evolves prompts from reflective feedback. It reports beating GRPO by 6% on average with up to 35 times fewer
     rollouts, and beating MIPROv2 by over 10% ([Agrawal et al., ICLR 2026, arXiv
     2507.19457](https://arxiv.org/abs/2507.19457); MIT licence).
   - *Change:* we feed it each scorer's per-case breakdown and the validator's failure messages, for the 3 to 5 weakest
     cloud specialists, and run the leakage check afterwards.
   - MIPROv2 is not a fit: the DSPy docs advise about 200 examples for it.
4. **A faster, better private model on CPU.** Each change is measured alone, on the same 24 cases, with p50 and p95
   latency.
   - **Model:** compare [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B) (Apache-2.0) with the current qwen3:4b.
   - **Schema-constrained output:** pass each frozen output schema as Ollama's `format`
     ([docs](https://docs.ollama.com/capabilities/structured-outputs)), so no repair call is spent within the 2-call
     budget. Format restrictions can hurt reasoning ([Let Me Speak Freely?, Tam et al., arXiv
     2408.02442](https://arxiv.org/abs/2408.02442)), so keep a short free-text rationale field first.
   - **Prompt caching and n-gram speculative decoding in llama.cpp's server**
     ([docs](https://github.com/ggml-org/llama.cpp/blob/master/docs/speculative.md)). Our outputs copy verbatim quotes
     from the input, which is the case where copying from a reference gave over 2 times speed-up ([LLMA, Yang et al.,
     arXiv 2304.04487](https://arxiv.org/abs/2304.04487)).
   - **Distillation:** on new synthetic cases (never eval cases), keep cloud outputs that pass the validator and the
     scorer, and LoRA-tune the 4B model on them ([Distilling Step-by-Step, Hsieh et al., Findings of ACL 2023, arXiv
     2305.02301](https://arxiv.org/abs/2305.02301)). Training needs a GPU; inference stays on the laptop. We will check
     the providers' terms on training with their outputs first.
   - **Hardware:** a GPU server with a 14B to 30B class model, measured the same way.

## 5. Order of work

Ordered by expected gain per hour of work:

1. Held-out v2 and a larger dev set; nothing else can be measured honestly without them.
2. `bid_leveling` parser ensemble: the largest gap, deterministic, CPU only.
3. The NLI support check in the grounding validator: it helps `submittal_compliance` and `product_equivalents_finder`
   and the trust score, in both profiles.
4. `submittal_compliance` spec segmentation.
5. `vendor_discovery` search loop and registry checks.
6. GEPA on the weakest cloud prompts.
7. Private-profile changes, one at a time.
8. The trap work for `expediting_tracker` and `price_escalation_analyzer`.
