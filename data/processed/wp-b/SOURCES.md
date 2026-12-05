# WP-B data notes

Derived files used by the WP-B dev cases (dev sources only, see data/splits.yaml).

| File | Derived from | How | Licence note |
| --- | --- | --- | --- |
| evals/dev/submittal_compliance/scc_dev_003/docs/ups_datasheet_excerpt.pdf | data/raw/datasheets/schneider_galaxy_vx_ups_tech_spec.pdf (pages 32, 33, 67) | pages copied, then three recorded text edits (case.json provenance.seeded_edits) | manufacturer document, kept as a small excerpt for test use only |
| evals/dev/submittal_compliance/scc_dev_004/docs/ups_datasheet_excerpt.pdf | same source and pages | two recorded text edits | same |
| evals/dev/submittal_compliance/scc_dev_001, 002, 006 docs | synthetic, `evals/dev/submittal_compliance/build_cases.py` (seeds 21, 22) | rendered with kaya.datagen from a key, fictional company names from the dev pool | carry the footer "Synthetic test document, Kaya hackathon" |
| evals/dev/submittal_register_builder/*/case.json | data/processed/ufgs_parsed (WP-DATA reference parse of the dev UFGS sections) | keys copied by `build_cases.py` | UFGS is public (US government) |
