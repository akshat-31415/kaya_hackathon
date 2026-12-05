# Submittal register builder

This specialist makes no model calls. Python parses the SUBMITTALS paragraph of each specification section (SD codes,
item descriptions, "G" Government-approval classification), cites each item's text in that paragraph, and numbers the
register. A document without a SUBMITTALS paragraph is reported as not found.
