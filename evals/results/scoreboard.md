# Scoreboard

Updated 2026-12-05T20:10:50Z. Primary metric per specialist as defined in plan.md section 13; headline numbers are held-out only. Latency is wall time per run; cost is the paid-tier equivalent (the free tier bills $0).

| split | profile | specialist | tier | n | primary | schema valid | citation validity | invented entities | traps handled | median tokens | median cost $ | latency p50 / p95 s | model |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dev | cloud | lead_time_predictor | 1 | 5 | 1.0 | 1.0 | 1.0 | 0 | 2/2 | 0 | 0.0 | 0.01 / 2.05 | gemini:gemini-3.5-flash-lite |
| dev | cloud | procurement_log_builder | 2 | 3 | 1.0 | 1.0 | 1.0 | 0 | 1/1 | 0 | 0.0 | 0.02 / 2.15 | gemini:gemini-3.5-flash-lite |
| dev | cloud | schedule_delivery_risk | 1 | 5 | 1.0 | 1.0 | 1.0 | 0 | 1/1 | 4144 | 0.0 | 44.22 / 70.67 | gemini:gemini-3.6-flash, nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b |
| dev | cloud | spec_requirements_extractor | 2 | 3 | 0.641 | 1.0 | 1.0 | 0 | 1/1 | 11631 | 0.022346 | 45.97 / 599.57 | gemini:gemini-3.6-flash |
