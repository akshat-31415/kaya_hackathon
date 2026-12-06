# DATA.md: sources, generators, splits

**No confidential client data is used anywhere in this repository.** Every input is either a public document (US
government publications, publicly downloadable vendor data sheets, public web pages) or synthetic data that we generate.

**What leaves the machine.** The cloud profile sends prompts and documents to third-party free-tier APIs (Google Gemini,
NVIDIA's API catalog). Free-tier providers may use prompts and outputs to improve their products, so we send only the
public and synthetic data described here. Confidential projects should use the private profile (a local model, no
internet; see `docs/PRIVATE_DEPLOYMENT.md`) or a paid provider whose terms you have checked.

Every raw file is listed with URL, fetch date, sha256 and licence note in `data/raw/SOURCES.md` (written by
`scripts/download_data.py sources`). This file explains how each source is used.

## Sources

All fetched 2026-12-05 unless noted. "Licence" is our reading, not legal advice.

| Source | URL (exact URLs and sha256 in `data/raw/SOURCES.md`) | Licence note | Use | Split |
| --- | --- | --- | --- | --- |
| UFGS Division 26 (Unified Facilities Guide Specifications), zip of 45 `.SEC` files and 2 PDFs | https://legacy.wbdg.org/FFC/DOD/UFGS/ | US government work, public domain | Spec parsing (`spec_requirements_extractor`, `submittal_register_builder`), submittal compliance cases, the demo | by section, see `data/splits.yaml` |
| Vendor data sheets: Cummins, Schneider Electric (2), Generac, Kohler, Caterpillar (dealer copy) | cummins.com, download.se.com, generac.com, resources.kohler.com, tractors.com.sg (exact URLs in SOURCES.md; one Schneider URL was not recorded at download) | Publicly downloadable from the manufacturers. We redistribute them unmodified in this public repository for non-commercial research evaluation; copyright stays with each manufacturer, and we remove any file on request (open an issue) | Data-sheet extraction, submittal compliance and product-equivalent cases | dev: Cummins, Schneider Galaxy VX tech spec; held-out: the other four |
| State DOT bid tabulations: Mississippi, Connecticut, Tennessee | mdot.ms.gov, portal.ct.gov, tn.gov (exact URLs in SOURCES.md) | Public records published by state DOTs | Real bid-tab layouts for `bid_leveling` and `bid_math_checker` cases | MS dev; CT, TN held-out |
| BLS Producer Price Index, API v1, 9 series | https://api.bls.gov/publicAPI/v1/timeseries/data/ | US government work, public domain | `price_escalation_analyzer` index values and cases | dev: WPU1174, PCU335311335311; held-out: the other 7 |
| Lead-time sources: Wood Mackenzie/ACP report, NIAC draft report, POWER, Data Center Frontier, Capacity, Wood Mackenzie article | URLs in SOURCES.md | NIAC draft: US government work. The others: copyrighted by their publishers. We keep the downloaded PDF or page text, with its URL, only so the grounding validator can check quotes; we remove any file on request | `data/processed/lead_time_reference.csv` (13 rows, each with a verbatim quote checked against the saved text) | shared reference; held-out cases use leave-one-source-out |
| OFAC SDN list | https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.CSV | US government work, public domain | Sanctions screening at runtime | runtime |
| trade.gov Consolidated Screening List | https://data.trade.gov/downloadable_consolidated_screening_list/v1/consolidated.csv | US government work, public domain | Sanctions and debarment screening at runtime | runtime |
| SEC EDGAR, Vertiv (company facts and submissions) | https://data.sec.gov/api/xbrl/companyfacts/CIK0001674101.json and `.../submissions/CIK0001674101.json` | US government work, public domain | Public-company financial example for `vendor_prequalification` | runtime and demo |
| Tesseract English model `eng.traineddata` (tessdata_fast) | https://github.com/tesseract-ocr/tessdata_fast/raw/main/eng.traineddata | Apache License 2.0 | OCR of PNG scans and text-less PDF pages (PyMuPDF's built-in Tesseract), offline | engine, both splits |
| Cached web pages and search results | `demo/cache/web/` (saved search results and fetched pages from the demo run); at runtime, `$KAYA_HOME/.cache/` (not committed) | Public web pages, saved with URL and fetch time so quotes can be checked later. Publisher copyright applies; used in a research prototype only | Replaying the demo without a key or network; making web-dependent checks repeatable | demo, runtime |

**Not run.** SAM.gov exclusions and DOL inspection data (need API keys we did not have) and the CSLB contractor list
(form-only download, `data/raw/lists/cslb_status.txt`). Related checks in `vendor_prequalification` report `not_run`.
Sites that block scripts (wbdg.org, eaton.com, vertiv.com, cat.com, osha.gov) were not scraped, and we did not invent
substitutes; cached copies were used where we had them.

## Split policy

`data/splits.yaml` decides which raw source documents, BLS series, UFGS sections and name pools belong to dev and which
to held-out. Dev and held-out never share a raw source document, a seed range or a name pool. We tune prompts, code and
confidence thresholds on dev only; headline numbers come from held-out cases only. Lead-time reference rows and the
screening lists are shared runtime data, and the held-out lead-time cases exclude their own source (leave-one-source-out
through `eval_env`, see `evals/ANSWER_KEYS.md`).

- Seed ranges: dev is 1 to 9999; held-out is 10000 and up.
- Held-out cases were built by separate agents from different templates: WP-HO1 (100 cases, seeds 10050 to 10300)
  and WP-HO2 (80 cases, seeds 30001 to 30223). They live in `evals/heldout/`, which other agents never read; it is
  built and scored only through scripts that report counts. The held-out case contents are not described in this repo.
- `evals/leakage_check.py` searches `kaya/` (code, prompts, `spec.yaml`) and `evals/dev/` for distinctive strings from
  held-out cases (names, model numbers, long numbers, long quotes). The orchestrator ran it before every merge; reviewed
  exemptions (public standard designations, shared UFGS boilerplate, the makers of the real data sheets, shared
  runtime data) are in the script and in `evals/leakage_allowlist.txt`.
- Total held-out cases scored: 166 for the 26 active specialists (the other held-out cases belong to the 4 beta
  specialists and were not run).

## Answer-key contract

Dev and held-out cases use the same `answer_key` field names for each specialist, so a scorer written on dev runs
unchanged on held-out. The fields per specialist, the status rules (a trap expects `needs_review` or `not_found`; on a
case with an answer, `needs_review` scores 0), the text-matching rule (normalised, rapidfuzz `partial_ratio` at least
85) and the `eval_env` mechanism are in `evals/ANSWER_KEYS.md`. We never edit an answer key to make a specialist pass: a
wrong key is fixed in its generator, the case is regenerated, and the reason is recorded.

## Derived data (`data/processed/`, details in `data/processed/README.md`)

Parsed UFGS sections (45 files), bid-tab CSVs for the three real bid tabs, `bls_series.json` (9 series), the
lead-time reference (13 rows), name pools and `terms_checklist.yaml`. `terms_checklist.yaml` is our own standard
checklist, not an industry standard. Derived dev files for individual cases are listed in
`data/processed/wp-b/SOURCES.md`.

## Synthetic data and generators

Synthetic documents carry the footer "Synthetic test document, Kaya hackathon" and use fictional company and person
names from the pools below (`kaya/datagen/names.py` reads them). The shared writers are `kaya/datagen/pdf.py` (reportlab),
`png.py` (scans, PyMuPDF to PNG) and `xlsx.py` (openpyxl).

**Name pools.** Company names (`fictional_names_dev.txt`, `fictional_names_heldout.txt`, 300 each) and contact names
(`fictional_people_dev.txt`, `fictional_people_heldout.txt`, 100 each) come from `scripts/build_names.py`: dev seed 1234
(seed range 1 to 9999), held-out seed 20260 (range 10000 and up). The pools are disjoint, including the coined first
words. Each name was screened with rapidfuzz `token_set_ratio` against the OFAC SDN and trade.gov lists (names and
alternate names); candidates scoring 80 or more were dropped.

**Dev case generators** (seeds from the `provenance` of each dev case; all below 10000; `n` is the number of dev cases):

| Specialist | Generator | Dev seeds | n |
| --- | --- | --- | --- |
| #15 bid_leveling | `evals/dev/bid_leveling/gen_bids.py`, `build_cases.py` | 101 to 105 | 5 |
| #16 bid_exclusions_extractor | `gen_bids.py` | 201 to 203 | 3 |
| #17 bid_math_checker | `gen_bids.py`, `evals/dev/bid_math_checker/build_cases.py` | 301 to 303 | 3 |
| #19 award_memo_writer, #20 negotiation_brief | `gen_bids.result_from_plan` (bid_leveling results from seeded plans) | 401 to 403, 402 to 404 | 2 each |
| #18 commercial_terms_reviewer | `evals/dev/commercial_terms_reviewer/build_cases.py` | 21 to 23 | 3 |
| #29 price_escalation_analyzer | `evals/dev/price_escalation_analyzer/build_cases.py` | 11 to 17 | 7 |
| #8 sanctions_debarment_screen | `evals/dev/sanctions_debarment_screen/build_cases.py` | 11 to 37 | 3 |
| #7 vendor_prequalification | `evals/dev/vendor_prequalification/build_cases.py` | 41 to 59 | 5 |
| #6 vendor_discovery | `evals/dev/vendor_discovery/build_cases.py` | 100 to 104 | 5 |
| #30 supplier_risk_monitor | `evals/dev/supplier_risk_monitor/build_cases.py` | 201 to 202 | 2 |
| #21 submittal_compliance | `evals/dev/submittal_compliance/build_cases.py` (plus 2 excerpts of the dev Schneider sheet with recorded text edits) | 21 to 22 | 6 |
| #2 submittal_register_builder, #22 submittal_review_drafter | `evals/dev/<id>/build_cases.py` (keys from the dev UFGS parse, or from `submittal_compliance` results) | none (deterministic) | 3, 6 |
| #1 spec_requirements_extractor | hand-written keys on dev UFGS sections (`evals/dev/spec_requirements_extractor/build_cases.py`) | none | 3 |
| #5 lead_time_predictor | `kaya/specialists/lead_time_predictor/datagen.py` | none recorded | 5 |
| #4 procurement_log_builder | `kaya/specialists/procurement_log_builder/datagen.py` | 11 to 33 | 3 |
| #24 schedule_delivery_risk | `kaya/specialists/schedule_delivery_risk/datagen.py` | 101 to 505 | 5 |
| #9 product_equivalents_finder | `evals/dev/product_equivalents_finder/build_cases.py` and hand-written cases from the dev Cummins sheet | 4101 to 4103 | 8 |
| #10 certification_check, #11 country_of_origin_check | `build_cases.py` and hand-written cases | 4201 to 4202, 4301 | 4, 4 |
| #25 expediting_tracker | `evals/dev/expediting_tracker/build_cases.py` | 2701 to 2705 | 5 |
| #26 item_record_linker | `evals/dev/item_record_linker/build_cases.py` | 2601 to 2605 | 5 |
| #23 quote_po_reconciler | `evals/dev/quote_po_reconciler/build_cases.py` | 2801 to 2803 | 3 |
| #27 delivery_document_matcher | `evals/dev/delivery_document_matcher/build_cases.py` | 2901 to 2903 | 3 |
| #28 invoice_three_way_match | `evals/dev/invoice_three_way_match/build_cases.py` | 3001 to 3003 | 3 |

Dev cases total 106 for the 26 active specialists. Generators are re-run with `$KAYA_HOME/.venv/bin/python -m <module>`
or `python evals/dev/<id>/build_cases.py` from the repo root.

**Held-out generators.** WP-HO1: seeds 10050 to 10300; WP-HO2: seeds 30001 to 30223; both use the held-out name pool
(seed 20260) and the held-out raw sources in `data/splits.yaml`. Their scripts sit with the cases in `evals/heldout/`
and are not described further here.

## Scripts

`scripts/download_data.py` (downloads, BLS, UFGS unzip, SOURCES.md; idempotent, logs failures and continues),
`scripts/build_leadtime.py`, `scripts/parse_ufgs.py`, `scripts/parse_bidtabs.py`, `scripts/build_names.py`. Downloads
used a descriptive User-Agent, a low request rate and a cache.
