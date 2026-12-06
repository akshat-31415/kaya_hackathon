"""Evaluation harness: python -m kaya eval --specialist <id|all> --split dev|heldout [--limit N] (plan.md 10).

For each case `evals/<split>/<id>/<case_id>/case.json` (held-out cases live in $KAYA_HOME/evals/heldout/):
1. set the case's optional `eval_env` variables for that run only;
2. run the specialist with document paths resolved against the case folder;
3. apply `evals/scorers/<id>.py` (`score(case, envelope)`) plus the common checks of 10.3: schema valid, citation
   validity (share of evidence verified), invented entities (finding entities found in neither the input, the input
   documents nor the evidence), trap handling (`answer_key.expected_status`), tokens, latency and paid-equivalent cost;
4. write one JSON per case under $KAYA_HOME/runs/eval/<split>/<profile>/<id>/<case_id>.json (resumable: finished,
   non-failed cases are not re-run unless --rerun);
5. merge one row per (specialist, split, profile) into evals/results/scoreboard.json and regenerate scoreboard.md.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import statistics
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from kaya.engine import config, registry
from kaya.engine.cache import write_json_atomic
from kaya.engine.grounding import normalize
from kaya.schemas import Envelope

RESULTS_DIR = config.repo_root() / "evals" / "results"


def log(msg: str) -> None:
    """Progress output (stderr, so stdout stays clean for callers)."""
    print(msg, file=sys.stderr, flush=True)


# ------------------------------------------------------------------ cases

def load_cases(spec_id: str, split: str) -> list[tuple[Path, dict]]:
    """(case dir, case dict) for every case of one specialist, sorted by case id."""
    root = config.evals_dir(split) / spec_id
    if not root.is_dir():
        return []
    out = []
    for f in sorted(root.glob("*/case.json")):
        try:
            out.append((f.parent, json.loads(f.read_text())))
        except json.JSONDecodeError as e:
            log(f"  skipping {f.parent.name}: bad JSON ({e})")
    return sorted(out, key=lambda c: c[1].get("case_id", c[0].name))


@contextmanager
def case_env(env: dict | None) -> Iterator[None]:
    """Set environment variables for one case and restore them afterwards."""
    saved = {k: os.environ.get(k) for k in (env or {})}
    try:
        for k, v in (env or {}).items():
            os.environ[k] = "" if v is None else str(v)
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def result_path(split: str, profile: str, spec_id: str, case_id: str) -> Path:
    """Where one case's result is stored."""
    return config.runs_dir() / "eval" / split / profile / spec_id / f"{case_id}.json"


# ------------------------------------------------------------------ common checks

def _docs_text(case_dir: Path, case_input: Any) -> str:
    """Text of the case's input documents (every {"path": ...} in the input), for the invented-entity check."""
    from kaya.engine import ingest

    paths: list[str] = []

    def walk(o: Any) -> None:
        if isinstance(o, dict):
            if isinstance(o.get("path"), str):
                paths.append(o["path"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(case_input)
    texts = []
    for p in paths:
        try:
            texts.append(ingest.ingest(p, case_dir).full_text())
        except Exception:  # unreadable documents simply add no support text
            continue
    return "\n".join(texts)


NAME_FIELDS = {"vendor", "manufacturer", "model", "bidder", "company", "matched_name", "recommended_bidder", "name"}


def _name_values(obj: Any) -> list[str]:
    """String values of name-like fields anywhere in a Result."""
    out: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in NAME_FIELDS and isinstance(v, str) and v.strip():
                out.append(v)
            elif k in NAME_FIELDS and isinstance(v, dict) and isinstance(v.get("name"), str):
                out.append(v["name"])
            else:
                out += _name_values(v)
    elif isinstance(obj, list):
        for v in obj:
            out += _name_values(v)
    return out


def _supported(name: str, support: str) -> bool:
    from rapidfuzz import fuzz

    n = normalize(name)
    return not n or n in support or (len(n) >= 4 and fuzz.partial_ratio(n, support) >= 90)


def invented_entities(env: dict, support: str) -> list[str]:
    """Entities not backed by the input, the input documents or the evidence: surviving finding entities and
    name-like Result fields (fuzzy >= 90), plus findings grounding removed for unsupported entities."""
    out = [ent for f in env.get("findings") or [] for ent in f.get("entities") or [] if not _supported(ent, support)]
    out += [v for v in _name_values(env.get("result") or {}) if not _supported(v, support)]
    out += [w for w in env.get("warnings") or [] if "removed: entities not found" in w]
    return out


def common_checks(spec: Any, case: dict, case_dir: Path, env: dict) -> dict:
    """Schema validity, citation validity, invented entities, trap handling, usage."""
    schema_ok = True
    try:
        Envelope.model_validate(env)
        if env.get("result") is not None:
            spec.Result.model_validate(env["result"])
    except Exception:
        schema_ok = False
    evidence = env.get("evidence") or []
    cited = len(evidence)
    verified = sum(1 for e in evidence if e.get("verified"))
    support = normalize(json.dumps(case.get("input", {})) + " " + _docs_text(case_dir, case.get("input", {})) + " "
                        + " ".join(e.get("quote", "") for e in evidence))
    invented = invented_entities(env, support)
    expected = case.get("answer_key", {}).get("expected_status", "ok")
    expected = [expected] if isinstance(expected, str) else list(expected)
    is_trap = case.get("kind") == "trap" or "ok" not in expected
    usage = env.get("usage") or {}
    return {"schema_valid": schema_ok, "evidence": cited, "evidence_verified": verified,
            "citation_validity": round(verified / cited, 4) if cited else None,
            "invented_entities": len(invented), "invented_examples": invented[:5],
            "trap": is_trap, "trap_handled": (env.get("status") in expected) if is_trap else None,
            "status_expected": env.get("status") in expected,
            "tokens": (usage.get("input_tokens") or 0) + (usage.get("output_tokens") or 0),
            "cost_usd": usage.get("est_cost_usd") or 0.0, "latency_s": usage.get("latency_s") or 0.0,
            "model": f"{usage.get('provider')}:{usage.get('model')}", "llm_calls": usage.get("llm_calls") or 0,
            "cache_hit": usage.get("cache_hit")}


def apply_scorer(spec_id: str, case: dict, env: dict) -> dict:
    """evals/scorers/<id>.py score(case, envelope); a missing scorer gives primary None."""
    try:
        mod = importlib.import_module(f"evals.scorers.{spec_id}")
    except ModuleNotFoundError:
        return {"primary": None, "metrics": {}, "passed": None, "notes": "no scorer"}
    try:
        out = mod.score(case, env)
        out.setdefault("metrics", {})
        return out
    except Exception as e:  # a scorer bug must not lose the run
        return {"primary": 0.0, "metrics": {}, "passed": False, "notes": f"scorer error: {type(e).__name__}: {e}"}


# ------------------------------------------------------------------ running

def run_case(spec: Any, case_dir: Path, case: dict, split: str, profile: str, rerun: bool) -> dict:
    """Run (or load) one case and return its stored record."""
    from kaya.engine.runner import run_specialist

    cid = case.get("case_id", case_dir.name)
    path = result_path(split, profile, spec.id, cid)
    if path.is_file() and not rerun:
        rec = json.loads(path.read_text())
        if rec.get("envelope", {}).get("status") != "failed":
            rec["score"] = apply_scorer(spec.id, case, rec["envelope"])  # re-score with the current scorer
            rec["common"] = common_checks(spec, case, case_dir, rec["envelope"])
            write_json_atomic(path, rec)
            return rec
    t0 = time.monotonic()
    with case_env(case.get("eval_env")):
        env = run_specialist(spec.id, case.get("input", {}), base_dir=case_dir).model_dump(mode="json")
        rec = {"case_id": cid, "specialist": spec.id, "split": split, "profile": profile, "kind": case.get("kind"),
               "ran_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "wall_s": round(time.monotonic() - t0, 2), "envelope": env,
               "score": apply_scorer(spec.id, case, env), "common": common_checks(spec, case, case_dir, env)}
    write_json_atomic(path, rec)
    return rec


def _parse_deadline(text: str | None) -> float | None:
    if not text:
        return None
    t = text.strip().rstrip("Zz")
    now = datetime.now(timezone.utc)
    try:
        if "T" in t or "-" in t:
            dt = datetime.fromisoformat(t).replace(tzinfo=timezone.utc)
        else:
            hh, mm = (int(x) for x in t.split(":")[:2])
            dt = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if dt < now and (now - dt).total_seconds() > 12 * 3600:
                dt = dt.replace(day=now.day + 1)
    except ValueError:
        raise SystemExit(f"bad --deadline {text!r}; use HH:MM[Z] or ISO time")
    return dt.timestamp()


def _log_rec(rec: dict) -> None:
    s, c = rec["score"], rec["common"]
    log(f"  {rec['case_id']:<28} {rec['envelope']['status']:<12} primary={s.get('primary')} "
        f"cites {c['evidence_verified']}/{c['evidence']} invented={c['invented_entities']} "
        f"{c['model']} {c['latency_s']}s {s.get('notes', '')[:160]}")


def _case_job(spec_id: str, case_dir: str, case: dict, split: str, profile: str, rerun: bool,
              deadline: float | None) -> dict | None:
    """Run one case in a worker process (its own os.environ, so eval_env stays isolated)."""
    if deadline and time.time() > deadline:
        return None
    return run_case(registry.get_spec(spec_id), Path(case_dir), case, split, profile, rerun)


def evaluate(spec_ids: list[str], split: str, limit: int | None = None, rerun: bool = False,
             deadline: float | None = None, case_filter: str | None = None, workers: int = 1) -> dict[str, list[dict]]:
    """Run the cases of several specialists; returns {spec_id: [records]}.

    workers > 1 runs cases in parallel worker processes (the shared limiter and caps still apply)."""
    profile = config.profile()
    jobs: list[tuple[str, Path, dict]] = []
    for sid in spec_ids:
        cases = load_cases(sid, split)
        if case_filter:
            cases = [c for c in cases if c[1].get("case_id") == case_filter]
        if limit:
            cases = cases[:limit]
        if cases:
            log(f"== {sid} ({split}, {profile}): {len(cases)} cases")
        jobs += [(sid, d, c) for d, c in cases]
    out: dict[str, list[dict]] = {}
    if workers <= 1:
        for sid, case_dir, case in jobs:
            if deadline and time.time() > deadline:
                log("  deadline reached: not starting more cases")
                break
            rec = run_case(registry.get_spec(sid), case_dir, case, split, profile, rerun)
            _log_rec(rec)
            out.setdefault(sid, []).append(rec)
        return out
    from concurrent.futures import ProcessPoolExecutor, as_completed

    with ProcessPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_case_job, sid, str(d), c, split, profile, rerun, deadline): sid for sid, d, c in jobs}
        for f in as_completed(futs):
            try:
                rec = f.result()
            except Exception as err:  # a crashed case must not stop the run
                log(f"  {futs[f]}: case crashed: {err!r}")
                continue
            if rec is None:
                continue
            _log_rec(rec)
            out.setdefault(futs[f], []).append(rec)
    for sid in out:
        out[sid].sort(key=lambda r: r["case_id"])
    return out


# ------------------------------------------------------------------ scoreboard

def summarize(spec_id: str, split: str, profile: str, recs: list[dict]) -> dict:
    """One scoreboard row."""
    prim = [r["score"]["primary"] for r in recs if r["score"].get("primary") is not None]
    com = [r["common"] for r in recs]
    traps = [c for c in com if c["trap"]]
    cv = [c["citation_validity"] for c in com if c["citation_validity"] is not None]
    lat = sorted(c["latency_s"] for c in com)
    spec = registry.get_spec(spec_id)
    return {"specialist": spec_id, "tier": spec.tier, "status": spec.status, "split": split, "profile": profile,
            "n": len(recs), "primary": round(statistics.mean(prim), 4) if prim else None,
            "schema_valid": round(sum(c["schema_valid"] for c in com) / len(com), 4) if com else None,
            "citation_validity": round(statistics.mean(cv), 4) if cv else None,
            "invented_entities": sum(c["invented_entities"] for c in com),
            "traps_handled": f"{sum(1 for c in traps if c['trap_handled'])}/{len(traps)}",
            "median_tokens": statistics.median([c["tokens"] for c in com]) if com else None,
            "median_cost_usd": round(statistics.median([c["cost_usd"] for c in com]), 6) if com else None,
            "latency_p50_s": round(statistics.median(lat), 2) if lat else None,
            "latency_p95_s": round(lat[min(len(lat) - 1, int(round(0.95 * (len(lat) - 1))))], 2) if lat else None,
            "models": sorted({c["model"] for c in com if c["llm_calls"]}),
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def write_scoreboard(rows: list[dict]) -> None:
    """Merge rows into evals/results/scoreboard.json (keyed by split|profile|specialist) and rewrite the .md."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / "scoreboard.json"
    data = json.loads(path.read_text()) if path.is_file() else {}
    data.setdefault("rows", {})
    for r in rows:
        data["rows"][f"{r['split']}|{r['profile']}|{r['specialist']}"] = r
    data["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    path.write_text(json.dumps(data, indent=2) + "\n")
    lines = ["# Scoreboard", "", f"Updated {data['updated_at']}. Primary metric per specialist as implemented in "
             "`evals/scorers/`; headline numbers are held-out only. Latency is wall time per run; cost is the paid-tier "
             "equivalent (the free tier bills $0).", "",
             "| split | profile | specialist | tier | n | primary | schema valid | citation validity | invented "
             "entities | traps handled | median tokens | median cost $ | latency p50 / p95 s | model |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for key in sorted(data["rows"], key=lambda k: (k.split("|")[0] != "heldout", k)):
        r = data["rows"][key]
        lines.append(f"| {r['split']} | {r['profile']} | {r['specialist']} | {r['tier']} | {r['n']} | {r['primary']} | "
                     f"{r['schema_valid']} | {r['citation_validity']} | {r['invented_entities']} | "
                     f"{r['traps_handled']} | {r['median_tokens']} | {r['median_cost_usd']} | "
                     f"{r['latency_p50_s']} / {r['latency_p95_s']} | {', '.join(r['models']) or 'none'} |")
    (RESULTS_DIR / "scoreboard.md").write_text("\n".join(lines) + "\n")


def main(args: argparse.Namespace) -> int:
    """CLI entry (called by kaya.cli)."""
    if args.specialist == "all":
        specs = registry.all_specs() if getattr(args, "include_beta", False) else registry.active_specs()
        ids = [s.id for s in specs if not args.tier or s.tier == args.tier]
    else:
        ids = [args.specialist]
    limit = args.per_specialist or args.limit
    results = evaluate(ids, args.split, limit=limit, rerun=args.rerun, deadline=_parse_deadline(args.deadline),
                       case_filter=getattr(args, "case", None),
                       workers=getattr(args, "workers", 1) or 1)
    rows = [summarize(sid, args.split, config.profile(), recs) for sid, recs in results.items() if recs]
    if rows and not args.no_scoreboard and not getattr(args, "case", None):
        write_scoreboard(rows)
    for r in rows:
        print(f"{r['specialist']}: n={r['n']} primary={r['primary']} schema={r['schema_valid']} "
              f"citations={r['citation_validity']} invented={r['invented_entities']} traps={r['traps_handled']} "
              f"p50={r['latency_p50_s']}s models={r['models']}")
    if not rows:
        print("no cases found")
    return 0
