# Scoreboard

Updated 2026-12-06T02:13:40Z. Primary metric per specialist as defined in plan.md section 13; headline numbers are held-out only. Latency is wall time per run; cost is the paid-tier equivalent (the free tier bills $0).

| split | profile | specialist | tier | n | primary | schema valid | citation validity | invented entities | traps handled | median tokens | median cost $ | latency p50 / p95 s | model |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dev | cloud | commercial_terms_reviewer | 2 | 3 | 0.963 | 1.0 | 1.0 | 0 | 1/1 | 12212 | 0.0 | 78.87 / 79.74 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| dev | cloud | price_escalation_analyzer | 1 | 7 | 1.0 | 1.0 | 1.0 | 0 | 4/4 | 3967 | 0.0 | 17.6 / 21.29 | nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| dev | cloud | spec_requirements_extractor | 2 | 3 | 0.9441 | 1.0 | 1.0 | 0 | 1/1 | 28478 | 0.022346 | 98.29 / 504.35 | gemini:gemini-3.6-flash, nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
