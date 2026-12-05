# Requests from WP-B

1. No shared-file change is required. WP-B made a backward-compatible change to its own
   `kaya/specialists/submittal_compliance/models.py`: `ComplianceItem` gained optional `section_ref`, `parameter` and
   `mandatory`. Reason: #22's stamp rule needs to know whether a deviation is mandatory (the frozen item had no such
   flag), and scorers need `section_ref` + `parameter` to match items when req_ids differ (key contract: "match by
   req_id, else section_ref+parameter").
2. For WP-HO2 / any author of #22 held-out inputs: to express a minor (non-mandatory) deviation, set
   `"mandatory": false` on that item of `input.compliance.items`. An item without the field counts as mandatory.
