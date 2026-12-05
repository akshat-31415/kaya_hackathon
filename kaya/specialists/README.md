# How to build a specialist

Worked example: `spec_requirements_extractor/` (the pilot). Read its `hooks.py` first; it uses every part of the
contract below. Engine code lives in `kaya/engine/` and is read-only for specialist work packages.

## 1. Files in `kaya/specialists/<id>/`

| File | Required | What it holds |
| --- | --- | --- |
| `spec.yaml` | yes | id, tier, status (`beta` until it passes G2, then `active`), description Amber routes on, model role, effort, tools, `max_turns`, `timeout_s`, `confidence_threshold` (plan.md 7.3) |
| `models.py` | yes | `Input` and `Result` (frozen at G1; flat, `X | None = None` optionals, `Literal` enums, no numeric constraints) |
| `prompt.md` | if the LLM is used | the job description; `engine/base_prompt.md` (shared rules) is prepended automatically |
| `hooks.py` | optional | deterministic pre/post work and custom LLM flows (below) |
| `tools.py` | optional | extra tools for the tool loop: `TOOLS = [Tool(name, description, ArgsModel, fn)]` |

The registry scans these folders; there is no central list. Tools are exposed over MCP for `status: active`
specialists (and beta ones when `KAYA_INCLUDE_BETA=1`).

## 2. The run pipeline

`run_specialist(id, request)` (`kaya/engine/runner.py`):
1. validate `request` against `Input` (failure -> `failed` envelope);
2. `hooks.prepare(inp, ctx)` if present: return a `Final` to finish without the LLM, or a dict merged into
   `ctx.facts` (shown to the model as Python-computed facts);
3. `hooks.run(inp, ctx)` if present, else the default path `engine/loop.py:default_run`: ingest every `DocumentRef` in
   the input, put the documents (within `KAYA_MAX_INPUT_TOKENS`) + input JSON + facts + given evidence in the prompt,
   run the tool loop if `spec.yaml` lists tools, then one structured call returning `FinalAnswer` = your `Result` +
   cited evidence + findings + status;
4. `hooks.postprocess(final, inp, ctx)` if present: deterministic checks and overrides; return the (modified) `Final`;
5. the engine validates the Result, runs grounding (`engine/grounding.py`, the only place `verified` is set),
   applies confidence rules (`engine/confidence.py`), decides the status and stores the run.

Errors, timeouts (`timeout_s`), quota exhaustion and offline cache misses become a `failed` envelope; never catch
them yourself and never write retry loops (the engine retries and fails over).

## 3. `ctx` (`kaya/engine/context.py: RunContext`)

| Member | Use |
| --- | --- |
| `ctx.ingest(doc_ref)` | parse a document (path relative to the case folder) -> `Document` with `units` (pages, rows, spec paragraphs, text chunks), each with a `locator` dict; registers it for citation |
| `ctx.documents` | `{source_id: Document}` ingested in this run |
| `ctx.add_evidence(source_id, quote, locator, title=None)` | register a verbatim quote, returns `"E3"`; duplicates reuse the id |
| `ctx.evidence_from_unit(doc, unit, quote=None)` | evidence for a whole row / paragraph / page (e.g. a CSV row from a lookup) |
| `ctx.finding(claim, evidence_ids, confidence, label=None, entities=None)` | a `Finding` with the next id |
| `ctx.llm(messages, result_model=None, tools=None, role=None, effort=None, max_tokens=None)` | one model call with the spec's role/effort, the run deadline and usage accounting; returns `LLMResponse` (`.parsed`, `.content`, `.tool_calls`, `.usage`) |
| `ctx.facts` | dict shown to the model in the default path |
| `ctx.warn(msg)` | add an envelope warning |
| `ctx.profile` | `"cloud"` or `"private"` (private: no web, keep to at most 2 LLM calls) |
| `ctx.remaining_s()`, `ctx.log(kind, data)` | time left; extra run-log steps |
| `ctx.spec` | the parsed `spec.yaml` (`ctx.spec.prompt_text()` = base rules + prompt.md) |

`Final(result, findings=[], status=None, confidence=None, reason=None, question=None, warnings=[], blocking=False,
main_finding_ids=None)`: `status=None` lets the engine decide (`ok` if confidence >= threshold and nothing blocks);
`"needs_review"`/`"not_found"` force it (give `reason`, and `question` for needs_review). `confidence=None` means the
mean of the findings (or of `main_finding_ids`).

## 4. Evidence and citations

- **The model cites, the engine verifies.** In the default path the model returns evidence drafts (new ids `M1, M2`,
  `source_id`, `page`/`section`/`row`+`sheet`/`url`, verbatim `quote`); the engine renumbers them to `E` ids and
  rewrites every `*evidence_id` / `*evidence_ids` field in your Result. Never set `verified` anywhere.
- **Python-computed facts cite their source rows.** Example (a lead-time CSV row or a screening-list hit):
  ```python
  doc = ctx.ingest(DocumentRef(path=str(csv_path)))          # rows: locator {"row": n}
  unit = doc.find_units({"row": row_no})[0]
  eid = ctx.evidence_from_unit(doc, unit)                   # quote = the row text
  f = ctx.finding("P50 is 44 weeks (survey average)", [eid], 0.9)
  ```
  For a number you computed (a sum, a CPM float), cite the inputs it came from and say "computed" in the claim; the
  number itself must come from Python, never from the model.
- **Check your own quotes in postprocess.** Grounding runs after postprocess and only lowers confidence or removes
  findings; it does not edit your Result. So a Result item must not rest on a quote that fails: either check
  quotes yourself as the pilot does (`grounding.quote_matches(quote, paragraph_text)`, falling back to the source
  text), or call `ids = ctx.verified_evidence_ids()` in `postprocess` and drop or null the items whose
  `evidence_id` is not in `ids`.
- Grounding: quote must appear at the locator (normalised; fuzzy >= 90 with all numbers exact). A finding without
  verified evidence is capped at 0.3; a finding whose `entities` (vendor/product/model names) are not in its evidence
  or the input is **removed**. So put every vendor, product and model number you name into `entities`.
- Web: `web_search` then `web_fetch` (only URLs from this run's results or inputs); fetched pages get
  `source_id = url_<hash>` and are verifiable. In the private profile both raise `OfflineMode`: report `not_run`.

## 5. Patterns

- **Pure Python** (e.g. screening): do everything in `prepare` and return a `Final`; no LLM call happens.
- **Python + one extraction call** (the pilot): `prepare` parses; `run` makes a few `ctx.llm(..., result_model=X)`
  calls with your own small models; Python assembles the Result, checks every value against the source text and
  registers evidence. Keep `main` calls per run small (batch).
- **Default tool loop**: no `run` hook; list tools in `spec.yaml`; write a good `prompt.md`; use `postprocess` to
  recompute numbers and enforce rules (e.g. "never merge records whose model numbers differ").
- Traps: decide `needs_review` / `not_found` deterministically where you can (wrong document type, missing data).
- Debug with `KAYA_FORCE_ROLE=light` (no main quota used); spend `main` calls on gate runs.

## 6. Dev cases, scorer, running

- Cases: `evals/dev/<id>/<case_id>/case.json` (plan.md 10.1) with documents in `docs/` (or relative paths to
  `data/raw/...` dev sources). `answer_key` fields are fixed in `evals/ANSWER_KEYS.md`; every case has
  `expected_status`. Optional `eval_env` sets environment variables for that case only. A small builder script next
  to the cases (see `evals/dev/spec_requirements_extractor/build_cases.py`) keeps them reproducible.
- Scorer: `evals/scorers/<id>.py` with `score(case, envelope) -> {"primary", "metrics", "passed", "notes"}`, the
  card's metric exactly; a non-trap case that is not `ok` scores 0. Helpers in `evals/metrics.py`. The harness adds
  schema validity, citation validity, invented entities and trap handling.
- Run one case: `$KAYA_HOME/.venv/bin/python -m kaya run <id> --input evals/dev/<id>/<case>/case.json`
- Run the dev set: `$KAYA_HOME/.venv/bin/python -m kaya eval --specialist <id> --split dev [--case <case_id>] [--rerun]`
  (per-case results under `$KAYA_HOME/runs/eval/`, resumable; scoreboard row in `evals/results/scoreboard.*`).
- `python -m kaya quota` shows usage against your cap; `python -m kaya list --all` shows every specialist.

## 7. Tests (offline, FakeLLM)

`tests/conftest.py` sets `KAYA_OFFLINE=1`, isolates runs/cache in a temp dir and installs a `FakeLLM` loaded from
`tests/fixtures/llm/*.json`. Add a fixture file for your specialist (rule format in `kaya/engine/fake.py`: match on
`specialist`, `result_model` name prefix, `phase` tools/final, a `match` substring, `after_tool`), or add rules in
code with the `fake_llm` fixture. Put tests in `tests/specialists/test_<id>.py`; see `tests/test_runner.py`
(`test_pilot_on_mini_spec`, `test_default_loop_tools_then_final`). `pytest` must pass offline before every commit.
