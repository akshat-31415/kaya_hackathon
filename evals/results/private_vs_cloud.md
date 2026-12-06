# Private vs cloud (held-out)

Generated 2026-12-06T07:15:35Z. Split: **heldout**, tier 1. Hardware: 13th Gen Intel(R) Core(TM) i5-1334U, 12 threads, 14.8 GiB RAM, no NVIDIA GPU, Linux 7.0.0-44-generic.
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
