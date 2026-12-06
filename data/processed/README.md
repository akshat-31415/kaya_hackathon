# data/processed: parsed and derived data

Everything here is produced by scripts in `scripts/` from the files in `data/raw/` (sources and hashes in
`data/raw/SOURCES.md`). Re-run from the worktree root with `$KAYA_HOME/.venv/bin/python scripts/<name>.py`.
All steps are deterministic and need no model calls.

| Output | Built by | Contents |
| --- | --- | --- |
| `bls_series.json` | `download_data.py bls` | 9 BLS PPI series, monthly points 2015-01 to 2026-10 (141 or 142 points each, 1,277 in all). |
| `lead_time_reference.csv` | `build_leadtime.py` | 13 lead-time rows with verbatim quotes (see below). |
| `ufgs_sec/` | `download_data.py ufgs` | The 45 original `.SEC` files from the Division 26 zip. |
| `ufgs_parsed/` | `parse_ufgs.py` | One JSON per section (45 files, 4,964 paragraphs, 942 submittal items). |
| `bidtabs/` | `parse_bidtabs.py` | Bid items per bidder and bidder totals for the three real bid tabs. |
| `fictional_names_{dev,heldout}.txt`, `fictional_people_{dev,heldout}.txt` | `build_names.py` | 300 company names and 100 person names per split. |
| `terms_checklist.yaml` | written by hand | Our own commercial-terms checklist, not an industry standard. |

## bls_series.json
Format: `{"fetched_at", "source_url", "series": {id: {"title", "points": [{"period": "YYYY-MM", "value"}]}}}`.
BLS API v1 (no key) allows at most 10 years per query, so two queries were made (2015-2024 and 2025-2026); the raw
responses are `data/raw/indexes/bls_ppi_2015_2024.json` and `bls_ppi_2025_2026.json`. M13 (annual average) points are
dropped. Titles come from our series labels and the NAICS names of the PCU codes, because the v1
response carries no titles. Values for the last months are preliminary (BLS footnote P). WPU10260314 has 141 points
because BLS returned no row for one month in 2015-2024 (119 monthly rows in that query); we did not fill it. Dev series: WPU1174, PCU335311335311; the rest are held-out
(`data/splits.yaml`).

## lead_time_reference.csv
Columns: `category,low_weeks,mid_weeks,high_weeks,as_of,source_url,quote,kind`. Only the lead-time sources listed in
`data/raw/SOURCES.md` are used. A row is kept only if its quote is found verbatim (whitespace-normalised) in a saved source under
`data/raw/leadtime/`; 13 rows were kept and 0 dropped. The Wood Mackenzie/ACP PDF and the NIAC text were cached
earlier; the four web pages were saved as text with URL and fetch time on 2026-12-05. Cells are empty when the source
gives one number (an average goes in `mid_weeks`). Conversions made in Python: 1 month = 4.345 weeks, 1 year = 52.14
weeks (the Capacity anecdote: "two years" = 104.3 weeks, "12 to 18 months" = 52.1 to 78.2 weeks). Two rows share one
quote where one sentence gives two values (the Capacity sentence; the Wood Mackenzie 2021 and 2024 averages).
`kind` is `survey_average`, `range`, `vendor_claim` (Generac's own claim) or `anecdote` (one speaker's view).

## ufgs_parsed
Format: `{"section_number", "title", "paragraphs": [{"ref", "part", "title", "text"}], "submittals": [...]}`.
- `ref` counts paragraphs by position: `1.4` is the fourth paragraph of Part 1, `2.2.1` its first sub-paragraph.
  Counts follow the SpecsIntact autonumbering (PRT > SPT > nested SPT). Outline items are written `a.`, `b.` (and `1.`
  at the second level); tables become lines of `cell | cell`.
- Notes to the specifier (`NTE`) are removed. Text in `[brackets]` is guide-spec selection text and is kept as is.
  Army/Navy/Air Force tailoring options (`TAI`) are kept. Dual units `<MET>75 mm</MET><ENG>3 inches</ENG>` read
  `75 mm (3 inches)`.
- Submittals: `sd_type`/`sd_title` from the "SD-nn Title" heading, `description` from the item,
  `government_approval` true when the item carries a "G" classification (790 of 942 items). The "S"
  (sustainability) classification is not counted as Government approval here, although the spec text says it needs
  Government review. `paragraph_ref` is the first paragraph outside the SUBMITTALS paragraph where the item name is
  used as a heading or defined term, or null when none matches (mostly items worded differently in the body).
- The split of sections into dev and held-out is in `data/splits.yaml`.

## bidtabs
Columns: `page,line_no,item_code,description,qty,unit,bidder,unit_price,extended`; totals files `bidder,total,page`.
`page` is the 1-based PDF page. Numbers have no `$` or thousands separators. Parsed with pdfplumber word positions.
- `msdot_110038301000` (dev): 400 rows = 50 items x 8 bidders. The tabulation prints unit prices only, so `extended`
  is `qty * unit_price` computed here and rounded to cents. The engineer's estimate is printed as a total only, so it
  appears as bidder `ENGINEER'S ESTIMATE` in the totals file and has no item rows. Per-bidder sums of `extended` equal
  the printed totals exactly.
- `ctdot_0320-0017` (held-out): 908 rows = 227 items x 4 bidders over 40 pages. Item codes keep their leading zeros as
  text. Unit prices are printed with 5 decimals. Quantities in parentheses (lump sums) are stored without the
  parentheses. Sums of `extended` equal the printed contract totals for all 4 bidders. The totals file holds the ranking
  page totals; the item pages repeat the same values.
- `tdot_20260814_SummaryOfBids` (held-out): the PDF holds 16 contracts in one letting. The file without a suffix holds
  the first contract only (CN261058, 125 rows = 25 items x 5 bidders). All 16 contracts are parsed into
  `tdot_20260814_SummaryOfBids__CNxxxxxx.csv` and `..._totals.csv` (the first appears in both), because the fixed
  column list has no contract column. TN has no line numbers, so `line_no` is the item order within the contract
  (`0001`...). For every contract and bidder, the sum of `extended` equals the printed total (61 of 61 checks).
Rows that cannot be read are skipped and reported on stderr; none were skipped in the final run.

## Names
`build_names.py` generates coined first words from syllables with `random.Random(seed)`: dev seed 1234, held-out seed
20260 (matching the ranges in `data/splits.yaml`). Company name = coined word + a generic trade phrase ("Power Systems",
"Switchgear Works", ...); person name = coined first name + coined surname. The dev and held-out pools share no coined
first word and no full name, and company and person pools share none either. Each candidate is screened with rapidfuzz
`token_set_ratio` (case-folded) against all 56,253 distinct names and alt names in `ofac_sdn.csv` and the trade.gov
list; candidates scoring 80 or more are dropped. Names are invented and may still resemble a real business by chance;
the screen only covers those two lists.

## terms_checklist.yaml
Our own standard checklist, not an industry standard: payment, warranty, liquidated damages, liability cap,
escalation, validity, delivery, title and risk, termination, indemnity. Each topic has `standard`, numeric
`acceptable` fields and `high_risk_if` sentences.

## Not done
- Units tables: skipped by decision; `kaya/lookups/units.py` implements units in code.
- SAM exclusions and DOL inspections: no keys. CSLB contractor list: the download page is a form with no direct file
  link, so nothing was fetched (`data/raw/lists/cslb_status.txt`); related checks report `not_run`.
