# Scoreboard

Updated 2026-12-06T03:37:42Z. Primary metric per specialist as implemented in `evals/scorers/`; headline numbers are held-out only. Latency is wall time per run; cost is the paid-tier equivalent (the free tier bills $0).

| split | profile | specialist | tier | n | primary | schema valid | citation validity | invented entities | traps handled | median tokens | median cost $ | latency p50 / p95 s | model |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| heldout | cloud | award_memo_writer | 3 | 3 | 1.0 | 1.0 | 1.0 | 0 | 1/1 | 1553 | 0.001507 | 2.08 / 2.2 | gemini:gemini-3.5-flash-lite |
| heldout | cloud | bid_exclusions_extractor | 2 | 5 | 1.0 | 1.0 | 1.0 | 0 | 1/1 | 4959 | 0.0 | 46.73 / 69.19 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| heldout | cloud | bid_leveling | 1 | 10 | 0.3311 | 1.0 | 1.0 | 0 | 2/2 | 45091.5 | 0.0 | 184.82 / 419.12 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| heldout | cloud | bid_math_checker | 2 | 5 | 0.72 | 1.0 | 1.0 | 0 | 0/1 | 0 | 0.0 | 0.02 / 0.58 | none |
| heldout | cloud | certification_check | 3 | 3 | 0.8778 | 1.0 | 1.0 | 0 | 1/1 | 6135 | 0.002718 | 3.77 / 3.81 | gemini:gemini-3.5-flash-lite |
| heldout | cloud | commercial_terms_reviewer | 2 | 5 | 0.9667 | 1.0 | 1.0 | 0 | 1/1 | 11365 | 0.0 | 61.43 / 127.64 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| heldout | cloud | country_of_origin_check | 3 | 3 | 0.6667 | 1.0 | 1.0 | 0 | 1/2 | 1046 | 0.000591 | 3.03 / 3.1 | gemini:gemini-3.5-flash-lite |
| heldout | cloud | delivery_document_matcher | 3 | 3 | 0.6 | 1.0 | 1.0 | 0 | 0/1 | 2730 | 0.001987 | 59.01 / 60.14 | gemini:gemini-3.5-flash-lite |
| heldout | cloud | expediting_tracker | 1 | 10 | 0.8 | 1.0 | 1.0 | 0 | 1/2 | 17532.0 | 0.0 | 84.62 / 137.78 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| heldout | cloud | invoice_three_way_match | 3 | 3 | 1.0 | 1.0 | 1.0 | 0 | 1/1 | 1779 | 0.001948 | 3.66 / 58.32 | gemini:gemini-3.5-flash-lite |
| heldout | cloud | item_record_linker | 1 | 10 | 0.9327 | 1.0 | 1.0 | 0 | 1/1 | 8627.5 | 0.0 | 92.69 / 130.83 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| heldout | cloud | lead_time_predictor | 1 | 10 | 0.8 | 1.0 | 1.0 | 0 | 3/3 | 0.0 | 0.0 | 0.04 / 2.63 | gemini:gemini-3.5-flash-lite |
| heldout | cloud | negotiation_brief | 3 | 3 | 1.0 | 1.0 | 1.0 | 0 | 1/1 | 2061 | 0.002462 | 60.15 / 61.28 | gemini:gemini-3.5-flash-lite |
| heldout | cloud | price_escalation_analyzer | 1 | 10 | 0.8 | 1.0 | 1.0 | 0 | 2/2 | 5408.0 | 0.0 | 24.32 / 32.92 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| heldout | cloud | procurement_log_builder | 2 | 5 | 0.8 | 1.0 | None | 0 | 1/1 | 0 | 0.0 | 0.05 / 2.54 | gemini:gemini-3.5-flash-lite |
| heldout | cloud | product_equivalents_finder | 1 | 10 | 0.7389 | 1.0 | 1.0 | 3 | 2/2 | 43326.5 | 0.0 | 73.09 / 352.15 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| heldout | cloud | quote_po_reconciler | 2 | 5 | 0.96 | 1.0 | 1.0 | 0 | 1/1 | 10215 | 0.0 | 53.01 / 69.42 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| heldout | cloud | sanctions_debarment_screen | 2 | 5 | 0.9664 | 1.0 | 1.0 | 0 | 1/1 | 0 | 0.0 | 0.99 / 4.12 | gemini:gemini-3.5-flash-lite |
| heldout | cloud | schedule_delivery_risk | 1 | 10 | 1.0 | 1.0 | 1.0 | 0 | 2/2 | 5058.5 | 0.0 | 24.96 / 49.31 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| heldout | cloud | spec_requirements_extractor | 2 | 5 | 0.333 | 1.0 | 1.0 | 0 | 1/1 | 74468 | 0.0 | 397.3 / 599.15 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| heldout | cloud | submittal_compliance | 1 | 10 | 0.5585 | 1.0 | 1.0 | 0 | 2/2 | 12806.0 | 0.0 | 51.3 / 309.82 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| heldout | cloud | submittal_register_builder | 2 | 5 | 1.0 | 1.0 | 1.0 | 0 | 1/1 | 0 | 0.0 | 0.19 / 0.39 | none |
| heldout | cloud | submittal_review_drafter | 2 | 5 | 1.0 | 1.0 | 1.0 | 0 | 1/1 | 716 | 0.000327 | 1.22 / 2.18 | gemini:gemini-3.5-flash-lite |
| heldout | cloud | supplier_risk_monitor | 3 | 3 | 1.0 | 1.0 | None | 0 | 2/2 | 0 | 0.0 | 27.81 / 38.06 | none |
| heldout | cloud | vendor_discovery | 1 | 10 | 0.433 | 1.0 | 1.0 | 0 | 2/2 | 19326.0 | 0.0 | 92.38 / 254.45 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| heldout | cloud | vendor_prequalification | 1 | 10 | 1.0 | 1.0 | 1.0 | 0 | 2/2 | 0.0 | 0.0 | 11.03 / 27.46 | none |
| dev | cloud | spec_requirements_extractor | 2 | 3 | 0.9441 | 1.0 | 1.0 | 0 | 1/1 | 28478 | 0.022346 | 98.29 / 504.35 | gemini:gemini-3.6-flash, nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| dev | cloud | submittal_compliance | 1 | 6 | 0.8172 | 1.0 | 1.0 | 0 | 1/1 | 8984.0 | 0.0 | 41.69 / 69.26 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
