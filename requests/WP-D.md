# Requests from WP-D (shared files; no action is needed to keep working, all have local workarounds)

1. `kaya/engine/ingest.py` (`_parse_csv`): a CSV is always read with a header row. `data/raw/lists/ofac_sdn.csv` has no
   header, so its first line becomes the header, data row n is file line n+1, and the first entry (ent_num 36) cannot be
   cited as a row. `kaya/lookups/screening.py` numbers OFAC rows from the first line, so a match's `row` is one more than
   the ingester's row. WP-D works around it in `sanctions_debarment_screen/hooks.py` (`row - 1`; the first entry is cited
   through its copy in the CSL file). A `header=False` option (or a `.csv` with no header detection for this file) in the
   ingester, or a `row` that already matches the ingester, would remove the workaround.
2. `evals/harness.py`: a scorer that returns `primary: None` is left out of the mean (good, used by vendor_discovery for
   capability-skipped cases). Please keep that behaviour.
