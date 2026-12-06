# Submittal register builder (#2)

Fully deterministic. `parse.py` reads the SUBMITTALS paragraph (SpecsIntact XML exactly, spec PDFs line by line); no model call. A document with no SD-coded items returns `not_found`.

Limits: only UFGS-style SUBMITTALS paragraphs; other spec formats return `not_found`. The "S" (sustainability) classification is not treated as Government approval, matching the reference parse in data/processed/README.md.
