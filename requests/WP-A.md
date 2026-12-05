# Requests from WP-A (none block the work package)

1. `kaya/engine/ingest.py::_parse_xlsx` drops text that a bid letter in a spreadsheet commonly sits in: a sheet where no
   row has two or more filled cells (a single-column letter) produces no units at all, and rows above a sheet's first
   two-cell row (a title, a paragraph, then a table) are not units either. Quotes from those cells cannot be cited.
   Local workaround: `bid_exclusions_extractor.hooks.ingest_bid` adds those rows as units with a sheet name and a
   character range as locator and re-registers the document under the same source_id. If the engine reader is fixed
   (for example one unit per non-empty row for sheets without a header, locator `{sheet, row}`), the workaround can go.
2. Held-out and dev numbers for bid_leveling and bid_exclusions_extractor depend on the main model; when Gemini main is
   rate limited the engine fails over to NVIDIA nemotron (slow: 40 to 110 s per call, and it ignored the line-number
   instructions in one run). WP-A added program-side matching so the result no longer depends on the model's line numbers.
