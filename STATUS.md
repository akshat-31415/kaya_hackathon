# STATUS.md (orchestrator memory; plan.md 12.6)

## Now
- **UTC:** 2026-12-06 05:45 · **Phase:** P4 · private held-out run 12/18 (3 specialists done: 1.0/1.0/1.0 private vs cloud) · fresh-clone test running
- **Final steps:** when the private run ends → `python scripts/finalize_docs.py` (fills README/HANDOFF private + quota,
  rebuilds deck) → review numbers in VIDEO_SCRIPT narration → `git add -f evals/heldout` → `git mv HANDOFF.draft.md
  HANDOFF.md` → commit → `git tag v1.0` → clean tree.
- **Stall:** Claude session limit hit ~19:20 UTC (all 6 subagents stopped), then the laptop's internet was down
  21:56–01:56 UTC. ~6.5 h lost. Last WP commits (UTC): wp-a 19:06, wp-b 19:03 (fix round committed), wp-c 18:23 (+2
  dirty), wp-d 18:02 (+4 dirty), wp-f 19:16 (+22 dirty), wp-p 18:54 (+2 dirty). WP-G/WP-H never started.
- **(ENDED ~05:50) LOW-USAGE MODE until 06:50 UTC (team, ~03:50): ≤1 subagent, sonnet only, no opus reviews (orchestrator checks),
  short briefs, no polling loops (long jobs in background, check rarely with one short command); defer token-heavy
  writing (HANDOFF, deck rebuild, README private results) until after 06:50 unless quick. After 06:50: back to ≤3.**
- **USAGE PACING (team, 02:30): at most 3 subagents at a time; let running ones finish before starting more; merge
  nearly-done work first; sonnet for WPs, opus only for reviews; short briefs/reviews. P3+P4 (held-out eval, HANDOFF,
  README, deck, video script by 14:30) are protected above all: cut WPs rather than squeeze them.**
- **Next action (old restart plan, now paced):** resume WP-C, WP-F, WP-D, WP-A (they keep their context) → re-review
  WP-B fixes (940fed3) and merge → as slots free: WP-G (#29 T1, #18 T2), WP-P resume, WP-H (#12 only).
- Worktrees: ../kaya-wp-{0,0m,data,e} done; ../kaya-wp-{a,b,c,d,f,p} in progress.

## Clock
- Actual launch: 2026-12-05 17:09 UTC (2h09 later than the planned 15:00). G1 target = 21:40 UTC.
- **Updated by the team at 17:30 UTC (plan.md section 2 edited):** P2 hard stop Sun 08:00 · private held-out run
  08:00–12:00 · Gemini quota reset 08:00 · feature freeze 11:30 · final held-out eval done 12:30 ·
  **HANDOFF.md by 14:30 UTC (20:00 IST), hard deadline, never later**. Use the extra time for quality, not cuts; hand
  off earlier if done. Cut rule times shifted with it (rule 4: 05:00, rule 5: 08:00, rule 6: 11:30).

## Gates
- **G0 (17:20 UTC): PASSED.** Preflight READY (runs/preflight-20261205T163746Z.txt, 16:37 UTC).
  Cloud main = gemini-3.6-flash, light = gemini-3.5-flash-lite, backup = NVIDIA nemotron-3.5-super-vl-120b-a12b.
  OpenRouter/Groq keys not set (chain = Gemini → NVIDIA). Tavily OK; DuckDuckGo returned no results.
  Ollama now installed with qwen3:4b (preflight ran before; 9B not pulled; RAM 14 GiB, ~10 GiB available).
- **G1 (18:24 UTC): PASSED** after review 1 FAIL + fixes; re-review FAIL only on 2 leakage-check number gaps (eval tool,
  0 hits on real held-out) → merged, follow-up assigned to WP-0. Held-out check_all vs main: HO1 100/0 errors, HO2 80/0.
- Next gates: G2: per WP (P2 until Sun 08:00). G3 freeze: 11:30. G4 hand-off: 14:30.

## Work packages
| WP | State | Branch | Notes |
| --- | --- | --- | --- |
| WP-0 | merged 18:24 (ada5d24) + follow-up e57ad43 (18:23) | wp-0 | done; main 11/100 | wp-0 | pilot dev 0.975 (n=3, gemini-3.6-flash), 178 tests offline pass (orchestrator re-ran), MCP smoke both profiles; main 7/100. Review 1 FAIL (4 blocking: leakage check misses names/money; case strings in prompts incl. held-out section id; tag cap bypass via failover; invented-entities metric ~always 0). Fixes sent 17:52 |
| WP-0M | done ~17:15 (88c2eca) | wp-0m | 94 tests pass; merged into wp-0 by WP-0 (not into main directly) |
| WP-HO1 | built 17:34 | main checkout, evals/heldout only | 100 cases, 20 traps, check_all OK vs wp-0m models. TODO after G1: re-run `evals/heldout/_build/check_all.py <main root>` (script, report counts only) |
| WP-DATA | merged 17:23 (879f551) | wp-data | 0 LLM calls; 13 lead-time rows (quotes re-verified by orchestrator), 9 BLS series, 45 UFGS parsed, MS/CT/TN bidtab CSVs, 300+100 names per split; CSLB/SAM/DOL not_run |
| WP-HO2 | built 17:43 (+ #22 mandatory-flag regen) | main checkout, evals/heldout only (_build_ho2) | 80 cases, check_all OK vs wp-0m. TODO after G1: re-run `evals/heldout/_build_ho2/check_all.py <main root>` |
| WP-C | merged 02:40 (c03b458; orchestrator check, no separate review subagent per pacing) | wp-c | #5/#24/#4 dev 1.0; #5 median P90/P10 = 5.45 (wide, reflects sources); LOO coverage 13/15 | wp-c | dev 1.0/1.0/1.0 on wp-0's unmerged engine (overlay); ~10 requests. After G1: merge main, re-run eval via harness, MCP check, then review |
| WP-A | merged 03:02 (fixes e140db0, orchestrator-checked) | wp-a | #15 1.0 (n=5), #16 0.97, #17 1.0, #19/#20 smoke | wp-a | #15 1.0 (n=5), #16 0.97, #17 1.0, #19/#20 smoke 1.0; #15 001-002 and #16 need re-runs; wide PDF bid tabs unsupported |
| WP-B | merged 02:05 | wp-b | #21 dev on main (nemotron): 0.903/1/1/1/trap 1, spec-only case 0.457 in 557 s → mean ~0.89; spec-only route is weak/slow (README limitation) | wp-b | #21 dev 0.98 (n=5 nemotron), #2 1.0 (deterministic), #22 1.0; gaps: images → needs_review (now OCR exists), spec-only route times out |
| WP-D | merged 02:58 (review 1 FAIL: 1 blocking #30 fix + #8 sibling-drop + docstring, applied by orchestrator 46fa786) | wp-d | sonnet; cap 80; ≤60 searches; message at G1 |
| WP-E | merged 19:03 (b35445a) | wp-e | #9 dev 1.0 (n=6), #10/#11 smoke 1.0. FAIL: #9 impossible-rating rule too narrow, unknown-category trap can go ok via web, scorer misses invented alternatives. #10/#11 OK |
| WP-P | merged 05:14 (95bf59d, orchestrator-checked) | wp-p | deploy script OK on 9B (smoke ok 301 s, 0 guard violations); dev private vs cloud (4B, n=2): #21 0.92 vs 0.95, #9 0.72 vs 1.0, #1 fails at 1800 s | wp-p | sonnet; cap 20; authorised to edit private-profile engine paths + pilot private path |
| WP-F | merged 02:26 (fixes 6095981, orchestrator-checked) | wp-f | #26 0.997, #25/#23/#28/#27 1.0 on dev | wp-f | sonnet; cap 80 |
| WP-G | merged 02:33 (fixes 59780ee, orchestrator-checked) | wp-g | #29 1.0 (n=7), #18 0.926 (n=3) |
| WP-DOCS1 | merged (ffce938) | wp-docs1 | README (PRIVATE_RESULTS placeholder), DATA.md |
| WP-DOCS2 | merged (d8cbb9f) | wp-docs2 | deck 10 slides + VIDEO_SCRIPT.md; re-run deck/build_deck.py after private_vs_cloud.json lands; re-check narration numbers |
| WP-H | CUT (02:30): all four stay beta (models only) | | |
| WP-INT helper | merged 03:15 (18b63ed) | wp-int | 10-step demo incl. #15, replay offline OK; fresh-clone passed on an early commit (re-run at P4) |

## Quota
- 17:47: gemini-3.6-flash 13 attempts today (WP-0 7, WP-C 6), flash-lite 8; Tavily 1; paid-equivalent $0.19.
- Gemini main RPD unknown (api_check rpd null) → assume 1,000 per plan 12.3 until a 429 tells us otherwise.
- Caps: WP-0 100, each specialist WP 80, HO1/HO2/P 20 each, WP-DATA 20.

## Decisions
1. P0 downloads (BLS, UFGS unzip, SOURCES.md) delegated to WP-DATA, which owns `scripts/download_data.py`;
   P0 wrote `data/splits.yaml` and `config/pricing.yaml` (prices from the Gemini pricing page, 2026-12-05).
2. Launch 2h late: G1 moved to 21:40 UTC; P2 shortens accordingly (plan section 2). P3/P4 unchanged.
3. Python in .venv is 3.14.4 (preflight OK, requirements installed).
4. WP-0's card is too large for one agent in 4.5 h: schemas + all 30 models.py/spec.yaml split into WP-0M (sonnet,
   no LLM calls, written straight from plan 7.1/7.2 and the cards). WP-0 merges wp-0m into wp-0.
5. WP-DATA skips the "units tables" item: units live in code in `kaya/lookups/units.py` (WP-0).
6. File-format contract between WP-DATA and WP-0 loaders fixed in both briefs (bls_series.json, lead_time_reference.csv,
   names files, ufgs_parsed JSON, bidtab CSVs, terms_checklist.yaml).
7. New schedule (team, ~17:12 UTC) applied to plan.md sections 2, 3, 4, 12.1, 13 (WP-P, WP-INT) and 15.
   `scripts/keep_building.sh` default deadline moved 13:30 → 15:00 UTC by atomic replace. The watchdog process
   already running (started before the change) keeps its old 13:30 cut-off: no auto-nudges 13:30–14:30 unless people
   restart it. P2 dev work still draws on day-1 quota until 08:00.
8. WP-0/WP-0M/WP-DATA briefs went out before the schedule change; their P1 deadlines are unchanged (G1 21:40).
9. `evals/ANSWER_KEYS.md` (a652c49): answer_key field names for all 30 specialists, shared by dev (WP) and held-out
   (HO) builders so scorers work on both; `eval_env` per case for lead-time leave-one-source-out. Sent to WP-0 and HO1.
10. Slots used before G1 for engine-independent work: WP-HO2 and WP-C (pre-engine phase) start at ~17:30 so P2 has
    a head start; WP-C integrates hooks/prompts after G1.
11. procurement_log_builder policy (long_lead = P50 ≥ 26 weeks; late/at_risk/on_track by P50/P90 order-by vs `today`)
    adopted from WP-C into evals/ANSWER_KEYS.md and sent to HO2.
12. Contract additions: #18 risk levels (high/medium/low vs terms_checklist), optional `mandatory` on #21 items (WP-B adds;
    HO2 regenerates #22 cases with it), clean-result statuses for #8/#30.
13. Queue order after A/B/C/D: WP-E (named T1 #9) before WP-P, F, G, H (plan 9 priority).
14. WP-0 ran the leakage check itself (allowed as a script) and renamed one dev-key parameter that collided with
    UFGS boilerplate in a held-out case; it loosened the check (round numbers, SD codes, P10/50/90, snake_case).
    The G1 review judges whether that loosening is safe.
15. **Gemini 3.6 Flash free tier = 20 requests/day/model** on this project (429 body, 18:22 UTC; exhausted until 08:00).
    Cloud `main` switched to NVIDIA nemotron-3.5-super-vl-120b-a12b (chain[0]); Gemini Flash second with rpd 20; light
    stays gemini-3.5-flash-lite (limit unknown). The headline held-out scoreboard will be measured on nemotron (plan 14
    rows 42/43: one model per scoreboard row, labelled). Cut rule 1 not triggered: nemotron's daily limit is unknown and
    51+ calls succeeded; re-evaluate if NVIDIA starts returning 429s. If people can add an OPENROUTER_API_KEY or
    GROQ_API_KEY to .env, api_check can add them as further backups (team decision, not required).
16. Final cloud held-out eval no longer depends on the 08:00 reset (nemotron) → it may start once specialists freeze;
    keep 08:00–12:30 as the window but start Tier 1 earlier if all Tier 1 are merged.
17. Only the orchestrator runs evals/leakage_check.py (hit reports name held-out strings). WP-0 dropped 4 dev key items
    that collided with common UFGS numbers in held-out cases; accepted (dev-side change only).
18. 18:35 UTC: nemotron at effort high: 11/62 calls hit `length`, 3 timed out (180 s). Engine now applies per-provider
    `features.effort_map` (nemotron high→medium, medium→low) and `max_tokens_multiplier` (2) from capabilities.json;
    cloud call timeout 300 s (6b6b9bd). Pilot dev re-run: 001 answered from Gemini cache (0.923), 002 failed (nemotron
    timeout → Gemini 429), 003 trap OK → row 0.641 (models: gemini). Re-running 002 on nemotron; the pilot's headline
    row must be re-measured on nemotron only (rule 43).
19. `python -m kaya eval --workers N` (d477497): parallel worker processes (eval_env isolated per process). Needed
    because nemotron runs take minutes; 180 held-out cases sequential would take ~15 h.
20. Leakage check refined (orchestrator, before merging WP-E): public standard designations (UL/ISO/IEC/NFPA/CSA/EPA
    Tier ...), rating tokens (1250kw), token/timeout budget lines in .py, and the makers of the real data sheets (in both
    splits by design) are exempt; number hits inside evals/dev are warnings (shared ratings are coincidence), number
    hits in kaya/ still fail; names/models/quotes anywhere still fail. WP-E's 143 raw hits were all of these kinds.
21. OCR added to ingest (61c6b08): PyMuPDF built-in Tesseract + public eng.traineddata (tessdata_fast, Apache-2.0,
    data/raw/ocr, sha256 in SOURCES.md). PNG scans → Document kind "scan" with page text; text-less PDF pages OCRed. Held-out
    sets contain PNG scans for #16, #21, #23, #27, #28, #29; without OCR those would all end needs_review. Works offline.
22. #22 stamp: a non-mandatory missing item is minor → approved_as_noted (recorded in ANSWER_KEYS.md). Possible later
    engine change: ingest exposes nested UFGS SUBMITTALS items as units (#2 currently cites a unit it appends itself).
23. **Cut decisions for the lost ~6.5 h (plan 15):** Tier 1 and Tier 2 first. WP-H cut to #12 rfq_package_drafter (T2);
    #3, #13, #14 stay beta (models only). WP-A's Tier 3 (#19, #20) and WP-F's Tier 3 (#27, #28) only if done by 05:00,
    else beta. WP-D #30 (T3) beta unless done by 05:00. Rule 4 at 05:00 UTC: any Tier 1 not past G2 gets a dedicated
    subagent. Rule 5 at 08:00: anything not past G2 → beta. Subagents capped at 4 (usage limit hit at 6).
24. Leakage check: round code constants (multiples of 500 ≤ 20000 in .py) and quotes/names that appear in the dev-split
    UFGS parsed text (shared UFGS boilerplate) are exempt. WP-B merged with 0 hard hits.
25. Team pacing rule (02:30): ≤3 subagents, opus only for reviews, short briefs; first session limit hit after ~7.5 h at
    4–6 subagents, next could land ~08:30–09:30. WP-H cut entirely (#3, #12, #13, #14 beta). No new WPs: remaining work
    is finishing A, C, D, F, G, P, then P3/P4. Six were running at 02:30 (A fix, C, G, P, 2 reviews): nothing new
    starts until ≤2 are running.
26. WP-C merged after an orchestrator check instead of an opus review (pacing): numbers are pure Python, scorers checked
    against the card. Leakage: shared lead-time reference text/URLs exempt (LOSO cases name them by design).
27. WP-D's review fixes applied by the orchestrator (small; saves an agent slot). Not done (non-blocking): #7 flags
    borderline matches without #8 adjudication (e.g. a real manufacturer vs a similar BIS name); LEGAL_TAIL suffixes;
    private-mode fictional vendor sanctions-only = pass (README limitation). Leakage: screening-list names and the
    cached SEC filing's company are shared runtime data (exempt).
28. Leakage: regex quantifiers ignored; `evals/leakage_allowlist.txt` holds orchestrator-reviewed coincidences (2 generic
    equipment descriptions in WP-F's dev generator). WP-F merged after orchestrator check of the review-specified fixes.
29. P3 plan (orchestrator): once WP-A merges (~04:30) → freeze specialist code for the eval (only fixes a failing test
    demands); recalibrate thresholds on dev; then the cloud held-out eval `python -m kaya eval --split heldout
    --specialist all --workers 6` (nemotron; does not need the 08:00 Gemini reset) starting ~05:00, Tier 1 first.
    Private held-out subset (21 cases, WP-P tooling) from ~06:00 in the background. WP-DOCS drafts from ~08:00.
30. Calibration (2b15681): plan 10.7 rule, but specialists with < 5 non-trap dev cases keep 0.70 (dev n=1–4 with all
    correct pushed every threshold to the 0.40 floor: no signal); correct = primary ≥ 0.8. Changed: #21 → 0.85, #22 → 0.40.
31. **Eval freeze 03:05 UTC (tag eval-freeze):** specialist code frozen for the held-out run (only fixes a failing test
    demands). Cloud held-out eval started 03:05: `--split heldout --specialist all --tier 1..3 --workers 6 --deadline
    11:00Z`, tag EVAL-HO, log runs/eval_heldout_cloud.log. `eval --specialist all` now covers active only.
32. 03:16: held-out Tier 1 progress 46 cases (0 failed). Next: WP-P report → private held-out subset; WP-DOCS at ~08:00
    (or earlier if the eval finishes); re-run scripts/fresh_clone_test.sh on the final tree in P4.
33. **Held-out cloud run 1 done 03:37** (180 cases, 0 run failures; schema 100%, citations 100% wherever cited). Summary in
    evals/results/heldout_cloud_run1_summary.txt + scoreboard. Invented entities 0 everywhere except #9 (3, one real case,
    manufacturer/model strings found in no input doc or evidence; confirmed by count-only script). Missed traps: #25 1/2,
    #17 0/1, #27 0/1, #11 1/2. Low: #15 0.33, #1 0.33, #6 0.43, #21 0.56.
34. **Integrity decision:** run 1 is the headline. No tuning on held-out results (CLAUDE.md: tune on dev only; the
    orchestrator may only inspect held-out via count-only scripts, so case-level debugging is not allowed). All 26 stay
    active (none crashes; low scorers route uncertainty to needs_review and invent nothing, except #9's 3); README/deck
    report per-specialist held-out vs target honestly, and HANDOFF lists the weak ones. Not marking low scorers beta:
    plan 15 rule 7 floor would then not be met and the weakness is reported, not hidden.
35. Next: WP-P report → private held-out subset (plan 10.8, 21 cases); WP-DOCS starts now (time is available; pacing ≤3).
36. P4 started early (03:50) because P3's cloud run finished at 03:37. Quota at 03:45: nemotron 455 attempts today,
    flash-lite 141, Gemini Flash 34 (capped), Tavily 130/1000 this month; paid-equivalent $0.64 (nemotron not priced).
37. CLI: `serve --profile private` now accepted (docs/MCP_SETUP.md form). Remaining: WP-P report → merge → private
    held-out subset (plan 10.8) → fill README PRIVATE_RESULTS + rebuild deck → fresh-clone test → commit evals/heldout
    (git add -f) → HANDOFF.md → tag v1.0.
38. Low-usage mode recorded (usage ~70% of the window resetting 06:50 UTC). Only WP-P running.
39. Private held-out subset started 05:16 (plan 10.8): 6 named Tier 1 specialists × first 3 held-out cases (vendor_discovery
    excluded: web), model qwen3:4b (`kaya-private-fast`, KAYA_MODEL_PRIVATE_OVERRIDE) because the 9B is ~2x slower and would
    hit the 1800 s run limit; fresh cache dir .cache-private-ho (WP-P: cache key ignores the think flag); sequential,
    nice 10, deadline 11:45Z, --no-scoreboard (cloud scoreboard stays the headline). Report: scripts/private_vs_cloud.py.
    Thinking off (WP-P: thinking on hit the run limit on 2/2 cases).
40. ~05:50: team ended low-usage mode: medium pace (≤2 subagents, sonnet; opus only if really needed) until 06:50, then ≤3.
    Deferred work started: HANDOFF.md draft (orchestrator), README private section + deck rebuild prepared, fresh-clone test.
41. HANDOFF drafted as HANDOFF.draft.md (the watchdog stops when HANDOFF.md exists). scripts/finalize_docs.py tested on
    partial private results (works; outputs reverted).
42. Fresh-clone test PASSED on 17e94cf (clone, venv, pip install, kaya list, offline pytest, MCP smoke).
