# Answer-key contract (dev and held-out)

Written by the orchestrator, 2026-12-05. Dev cases (written by each WP) and held-out cases (written by WP-HO1/HO2,
who never see the scorers) use the **same `answer_key` field names**, so a scorer written on dev runs unchanged on
held-out. A scorer must implement its WP card's primary metric exactly (plan.md 13) using these fields. Extra fields
are allowed; these are required unless marked optional.

## Common to every case
- `expected_status`: `"ok"` or a list of acceptable statuses. Traps use `["needs_review", "not_found"]` (or just one
  of them when only one is right). A non-trap case expecting `ok` scores 0 on the primary metric if the specialist
  returns `needs_review` (never count needs_review as correct on a non-trap case).
- Text matching: fields named `*_contains` hold a short distinctive substring of the seeded text; scorers match it
  against the output text with normalised case/whitespace and rapidfuzz `partial_ratio` ≥ 85.
- Money/numbers are floats; dates `YYYY-MM-DD`; bidders and vendors by the exact name used in the documents.
- Optional top-level `case.json` key `eval_env: {"VAR": "value"}`: environment variables the harness sets for that
  run only (used for leave-one-source-out). Specialist code never reads case ids or file names.

## Tier 1
| Specialist | `answer_key` fields |
| --- | --- |
| lead_time_predictor | `category` (str), `published_value_weeks` (float, the held-out source's value), `excluded_source_url` (str or null; the harness sets `eval_env.KAYA_LEADTIME_EXCLUDE_URLS` to it so `kaya/lookups/leadtime.py` drops those rows) |
| vendor_discovery | `rubric` (str: what makes a returned company relevant), `category` (str), `region` (str). No list of "correct" vendors (we never write vendor names from memory) |
| vendor_prequalification | `overall` (pass\|flag\|fail), `checks` (optional dict check → expected outcome) |
| product_equivalents_finder | `alternatives`: [{`manufacturer`, `model`, `source_path` (relative doc path or null), `per_requirement`: {req_id: meets\|falls_short\|unknown}, `overall`}] |
| bid_leveling | `exclusions`: [{`bidder`, `text_contains`, `item_key` (optional)}], `base_totals`: {bidder: float}, `leveled_totals`: {bidder: float}, `award`: bidder |
| submittal_compliance | `items`: [{`req_id`, `section_ref`, `parameter`, `status` (complies\|deviates\|missing\|not_applicable)}] (match by req_id, else section_ref+parameter), `wrong_product` (bool) |
| schedule_delivery_risk | `critical_items`: [item_key] (seeded, expected in the top 5), `milestone_impacts`: {activity_id: days (int)} |
| expediting_tracker | `final_promised`: {"<po_number>\|<line>": date}, `slips`: [{`po_number`, `line`, `slip_days`, `flag_on_message_id`}], `restart_after_message` (int index into messages, for kill-and-resume) |
| item_record_linker | `clusters`: [[record_id, ...]] (every record in exactly one list; singletons allowed), `near_miss_pairs`: [[record_id, record_id]] (must NOT be merged) |
| price_escalation_analyzer | `verdict`, `justified_pct` (float), `justified_amount` (float), `series_id` (str or null) |

## Tier 2
| Specialist | `answer_key` fields |
| --- | --- |
| spec_requirements_extractor | `section_number`, `requirements`: [{`section_ref`, `parameter`, `value` (str or number or null), `unit` (str or null)}] |
| submittal_register_builder | `submittals`: [{`spec_section`, `sd_type`, `description`}] |
| procurement_log_builder | `log`: {item_key: {`order_by_p50`, `order_by_p90`, `long_lead`, `status`}} |
| sanctions_debarment_screen | `matches`: [{`query`, `matched_name`, `list_name` (optional)}], `clear`: [query] |
| rfq_package_drafter | `mandatory_req_ids`: [req_id] |
| bid_exclusions_extractor | `bidder`, `items`: [{`type`, `text_contains`}] |
| bid_math_checker | `errors`: [{`bidder`, `line_no` (str or null), `kind`}] |
| commercial_terms_reviewer | `risky_clauses`: [{`topic`, `risk` (low\|medium\|high)}] |
| submittal_review_drafter | `stamp`, `must_comment_req_ids`: [req_id] |
| quote_po_reconciler | `mismatches`: [{`field`, `line_keys` (optional list)}] |

## Tier 3
| Specialist | `answer_key` fields |
| --- | --- |
| equipment_schedule_extractor | `items`: [{`tag` (optional), `description_contains`, `rating_value` (optional), `rating_unit` (optional), `qty` (optional)}] |
| certification_check | `certs`: {cert: confirmed\|not_found\|contradicted} |
| country_of_origin_check | `origin` (str or null) |
| bidder_question_responder | `needs_addendum` (bool), `answer_contains`: [str] (optional) |
| addenda_ack_checker | `per_bid`: {bidder: {`acknowledged`: [int], `missing`: [int]}} |
| award_memo_writer | `recommended_bidder` |
| negotiation_brief | `bidders`: [bidder], `rubric` (str) |
| delivery_document_matcher | `lines`: [{`doc_line`, `po_number`, `po_line`, `status`}] |
| invoice_three_way_match | `discrepancy_kinds`: [kind], `approve` (bool) |
| supplier_risk_monitor | `no_alerts_for`: [vendor] (fictional vendors), `rubric` (optional) |

## Semantics (clarifications, binding for scorers)
- Every case also has a top-level `trap` bool. Some non-trap keys accept `["ok", "needs_review"]` when the honest
  answer can legitimately be either; the scorer then grades the content only when the status is `ok`.
- Extra key fields may exist; scorers must not require them.
- bid_leveling: `base_totals` are the sums of the bid lines (recomputed), not the bidder's stated total. `exclusions`
  may include items with a `type` (exclusion, condition, alternate, ...). Items a bidder silently omits are listed
  in the optional `not_mentioned_items` (no text to match); exclusion recall uses `exclusions` only.
- schedule_delivery_risk: `critical_items` = items whose delay, applied alone, shifts a milestone. `milestone_impacts`
  = milestone early-finish shift with all delays applied together.
- price_escalation_analyzer: trap keys have `justified_pct` and `justified_amount` null.
- product_equivalents_finder: an alternative may have `model_aliases` (other spellings of the same model).
- lead_time_predictor: the primary metric is coverage (published value inside P10–P90); a case whose status is
  acceptable but returns no range counts as not covered unless `expected_status` is a trap status.
- procurement_log_builder (decided policy, since the card leaves it open): order_by = need_by − round_half_up(weeks×7)
  days − submittal_review_days − shipping_days, for P50 and P90 lead times; `long_lead` = P50 lead time ≥ 26 weeks;
  `status` = `late` if order_by_p50 < today, else `at_risk` if order_by_p90 < today, else `on_track`; `today` comes
  from the Input's `today` field; days_of_float_today = order_by_p50 − today in days.
- commercial_terms_reviewer risk levels against `data/processed/terms_checklist.yaml`: `high` = the clause matches a
  `high_risk_if` sentence; `medium` = it departs from the `acceptable` rule values without matching a `high_risk_if`
  sentence; `low` = within the acceptable values.
- submittal_compliance items carry an optional `mandatory` (bool or null), copied from the SpecRequirement, so
  submittal_review_drafter can apply its stamp rule; when it is null, the drafter treats the item as mandatory
  unless the item's note says it is advisory/optional.
- sanctions_debarment_screen and supplier_risk_monitor: a clean "nothing found" result may be `ok` or `not_found`;
  keys list the acceptable statuses explicitly.
- submittal_review_drafter stamp: a non-mandatory `missing` item is minor, like a non-mandatory deviation → it alone
  gives `approved_as_noted`; any mandatory deviates/missing → `revise_and_resubmit`; wrong product → `rejected`.
