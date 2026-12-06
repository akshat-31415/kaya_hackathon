# Private vs cloud (dev, qwen3:4b (kaya-private-fast), thinking off, n=2 per specialist)

Generated 2026-12-06T05:13:09Z. Split: **dev**. Hardware: 13th Gen Intel(R) Core(TM) i5-1334U, 12 threads, 14.8 GiB RAM, no NVIDIA GPU, Linux 7.0.0-44-generic.
Models: cloud: gemini:gemini-3.6-flash; cloud: nvidia:nvidia/nemotron-3.5-super-vl-120b-a12b; private: ollama:kaya-private-fast.

Compared 6 cases over 3 specialists, only cases that ran in both profiles. Specialists that need web research are excluded on both sides (private mode has no web): lead_time_predictor, vendor_discovery, vendor_prequalification, supplier_risk_monitor. `failed` counts runs that ended in status failed; they score 0 on the primary metric.

| specialist | n | primary cloud | primary private | difference | invented cloud / private | schema valid cloud / private | failed cloud / private | latency p50 / p95 s cloud | latency p50 / p95 s private | private tok/s (prompt / generation) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| spec_requirements_extractor | 2 | 0.9161 | 0.0 | -0.9161 | 0 / 0 | 1.0 / 1.0 | 0 / 2 | 98.29 / 504.35 | 1.93 / 1799.11 | 12611.3 / 3.97 |
| product_equivalents_finder | 2 | 1.0 | 0.72 | -0.28 | 0 / 10 | 1.0 / 1.0 | 0 / 0 | 36.47 / 57.56 | 484.94 / 687.46 | 21.4 / 2.0 |
| submittal_compliance | 2 | 0.9515 | 0.916 | -0.0355 | 0 / 0 | 1.0 / 1.0 | 0 / 0 | 39.67 / 46.08 | 444.03 / 605.68 | 28.0 / 3.66 |

**All compared cases.** Primary mean: cloud 0.9559, private 0.5453, difference -0.4106 (mean of per-specialist means, n=6 cases). Invented entities: cloud 0, private 10. Private latency p50 484.94 s, p95 1799.11 s. Private speed: prompt 28.6 tok/s, generation 2.9 tok/s (Ollama counters).

Limitations: small n, so differences of a few points are noise; private runs use thinking off, at most 2 model calls per run and no tool phase, so specialists whose cloud path needs more turns are handicapped by design.
