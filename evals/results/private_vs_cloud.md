# Private vs cloud (held-out)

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
