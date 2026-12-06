"""Build evals/results/private_vs_cloud.{md,json} from the per-case eval results of two profiles (plan.md 10.8).

    .venv/bin/python scripts/private_vs_cloud.py --split dev --tier 1 --label "dev, qwen3:4b" [--private-dir DIR]

Reads $KAYA_HOME/runs/eval/<split>/<profile>/<specialist>/<case>.json (written by `python -m kaya eval`). Only cases
present on BOTH sides are compared. Specialists whose spec lists a web tool are excluded on both sides (the private
profile has no web). Tokens per second come from Ollama's counters stored in each run's log. Nothing is estimated:
a figure with no data is printed as "n/a".
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kaya.engine import config, registry, runstore  # noqa: E402

RESULTS = ROOT / "evals" / "results"


def hardware_line() -> str:
    """CPU, threads, RAM, GPU as reported by this machine."""
    cpu = "unknown CPU"
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
        mem_kb = int(next(l for l in Path("/proc/meminfo").read_text().splitlines() if l.startswith("MemTotal")).split()[1])
        ram = f"{mem_kb / 1024 / 1024:.1f} GiB RAM"
    except (OSError, StopIteration, ValueError):
        ram = "RAM unknown"
    try:
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=5).stdout.strip() or "no NVIDIA GPU"
    except (OSError, subprocess.SubprocessError):
        gpu = "no NVIDIA GPU"
    import os
    return f"{cpu}, {os.cpu_count()} threads, {ram}, {gpu}, {platform.system()} {platform.release()}"


def load(split: str, profile: str, spec_id: str, base: Path | None = None) -> dict[str, dict]:
    """{case_id: record} for one specialist and profile."""
    d = (base or config.runs_dir() / "eval" / split) / profile / spec_id
    out = {}
    for p in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            rec = json.loads(p.read_text())
        except json.JSONDecodeError:
            continue
        out[rec.get("case_id", p.stem)] = rec
    return out


def pct(vals: list[float], q: float) -> float | None:
    """Nearest-rank percentile (same rule as the scoreboard)."""
    if not vals:
        return None
    v = sorted(vals)
    return round(v[min(len(v) - 1, int(round(q * (len(v) - 1))))], 2)


def speed(recs: list[dict]) -> dict:
    """Tokens per second from the Ollama counters in the run logs (private runs only)."""
    p_tok = p_s = o_tok = o_s = 0.0
    for r in recs:
        try:
            run = runstore.get_run(r["envelope"].get("run_id", "")) or {}
        except ValueError:  # a step log truncated at the store's size limit: leave this run out of the speed figures
            continue
        for st in run.get("steps", []):
            d = st["data"]
            if st["kind"] == "llm_response" and d.get("eval_s"):
                o_tok += d.get("output_tokens") or 0
                o_s += d["eval_s"]
                p_tok += d.get("input_tokens") or 0
                p_s += d.get("prompt_eval_s") or 0
    return {"generation_tok_s": round(o_tok / o_s, 2) if o_s else None,
            "prompt_tok_s": round(p_tok / p_s, 1) if p_s else None, "output_tokens": int(o_tok), "prompt_tokens": int(p_tok)}


def side(recs: list[dict]) -> dict:
    """Aggregate one profile's records for one specialist."""
    prim = [r["score"]["primary"] for r in recs if r["score"].get("primary") is not None]
    com = [r["common"] for r in recs]
    lat = [c["latency_s"] for c in com]
    return {"n": len(recs), "primary": round(statistics.mean(prim), 4) if prim else None,
            "schema_valid": round(sum(c["schema_valid"] for c in com) / len(com), 4) if com else None,
            "invented_entities": sum(c["invented_entities"] for c in com),
            "failed": sum(1 for r in recs if r["envelope"]["status"] == "failed"),
            "statuses": {s: sum(1 for r in recs if r["envelope"]["status"] == s)
                         for s in sorted({r["envelope"]["status"] for r in recs})},
            "latency_p50_s": pct(lat, 0.5), "latency_p95_s": pct(lat, 0.95),
            "models": sorted({c["model"] for c in com if c["llm_calls"]})}


def build(split: str, tier: int | None, label: str, private_dir: Path | None, cloud_dir: Path | None) -> dict:
    """Compare the two profiles on the cases both have."""
    rows, excluded = [], []
    all_priv: list[dict] = []
    for spec in registry.all_specs():
        if tier and spec.tier != tier:
            continue
        if any("web" in str(t) for t in (spec.tools or [])):
            excluded.append(spec.id)
            continue
        cloud = load(split, "cloud", spec.id, cloud_dir)
        priv = load(split, "private", spec.id, private_dir)
        ids = sorted(set(cloud) & set(priv))
        if not ids:
            continue
        c_recs, p_recs = [cloud[i] for i in ids], [priv[i] for i in ids]
        all_priv += p_recs
        c, p = side(c_recs), side(p_recs)
        diff = round(p["primary"] - c["primary"], 4) if None not in (p["primary"], c["primary"]) else None
        rows.append({"specialist": spec.id, "tier": spec.tier, "case_ids": ids, "cloud": c, "private": p,
                     "primary_diff": diff, "private_speed": speed(p_recs)})
    def mean_of(key: str, who: str) -> float | None:
        v = [r[who][key] for r in rows if r[who][key] is not None]
        return round(statistics.mean(v), 4) if v else None
    summary = {"specialists": len(rows), "cases": sum(len(r["case_ids"]) for r in rows),
               "cloud_primary_mean": mean_of("primary", "cloud"), "private_primary_mean": mean_of("primary", "private"),
               "invented_cloud": sum(r["cloud"]["invented_entities"] for r in rows),
               "invented_private": sum(r["private"]["invented_entities"] for r in rows),
               "private_speed": speed(all_priv),
               "private_latency_p50_s": pct([r["common"]["latency_s"] for r in all_priv], 0.5),
               "private_latency_p95_s": pct([r["common"]["latency_s"] for r in all_priv], 0.95)}
    if None not in (summary["cloud_primary_mean"], summary["private_primary_mean"]):
        summary["primary_diff_mean"] = round(summary["private_primary_mean"] - summary["cloud_primary_mean"], 4)
    return {"label": label, "split": split, "tier": tier, "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "hardware": hardware_line(), "web_dependent_excluded": excluded, "summary": summary, "rows": rows}


def render(rep: dict) -> str:
    """Markdown for the report."""
    s = rep["summary"]
    f = lambda v: "n/a" if v is None else v  # noqa: E731
    models = sorted({m for r in rep["rows"] for side_ in ("cloud", "private") for m in [f"{side_}: {x}" for x in r[side_]["models"]]})
    lines = [f"# Private vs cloud ({rep['label']})", "",
             f"Generated {rep['generated_at']}. Split: **{rep['split']}**"
             + (f", tier {rep['tier']}" if rep["tier"] else "") + f". Hardware: {rep['hardware']}.",
             f"Models: {'; '.join(models) or 'n/a'}.", "",
             f"Compared {s['cases']} cases over {s['specialists']} specialists, only cases that ran in both profiles. "
             "Specialists that need web research are excluded on both sides (private mode has no web): "
             f"{', '.join(rep['web_dependent_excluded']) or 'none in this selection'}. "
             "`failed` counts runs that ended in status failed; they score 0 on the primary metric.", "",
             "| specialist | n | primary cloud | primary private | difference | invented cloud / private | schema valid cloud / private "
             "| failed cloud / private | latency p50 / p95 s cloud | latency p50 / p95 s private | private tok/s (prompt / generation) |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rep["rows"]:
        c, p, sp = r["cloud"], r["private"], r["private_speed"]
        lines.append(f"| {r['specialist']} | {c['n']} | {f(c['primary'])} | {f(p['primary'])} | {f(r['primary_diff'])} | "
                     f"{c['invented_entities']} / {p['invented_entities']} | {f(c['schema_valid'])} / {f(p['schema_valid'])} | "
                     f"{c['failed']} / {p['failed']} | {f(c['latency_p50_s'])} / {f(c['latency_p95_s'])} | "
                     f"{f(p['latency_p50_s'])} / {f(p['latency_p95_s'])} | {f(sp['prompt_tok_s'])} / {f(sp['generation_tok_s'])} |")
    ps = s["private_speed"]
    lines += ["", f"**All compared cases.** Primary mean: cloud {f(s['cloud_primary_mean'])}, private {f(s['private_primary_mean'])}, "
              f"difference {f(s.get('primary_diff_mean'))} (mean of per-specialist means, n={s['cases']} cases). Invented entities: "
              f"cloud {s['invented_cloud']}, private {s['invented_private']}. Private latency p50 {f(s['private_latency_p50_s'])} s, "
              f"p95 {f(s['private_latency_p95_s'])} s. Private speed: prompt {f(ps['prompt_tok_s'])} tok/s, generation "
              f"{f(ps['generation_tok_s'])} tok/s (Ollama counters).", "",
              "Limitations: small n, so differences of a few points are noise; private runs use thinking off, at most 2 model calls "
              "per run and no tool phase, so specialists whose cloud path needs more turns are handicapped by design."]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--tier", type=int, default=1)
    ap.add_argument("--label", default="")
    ap.add_argument("--private-dir", type=Path, help="eval dir holding private/<spec>/ (default: $KAYA_HOME/runs/eval/<split>)")
    ap.add_argument("--cloud-dir", type=Path, help="eval dir holding cloud/<spec>/ (default: $KAYA_HOME/runs/eval/<split>)")
    ap.add_argument("--out", type=Path, default=RESULTS / "private_vs_cloud")
    a = ap.parse_args()
    rep = build(a.split, a.tier, a.label or a.split, a.private_dir, a.cloud_dir)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.with_suffix(".json").write_text(json.dumps(rep, indent=2) + "\n")
    a.out.with_suffix(".md").write_text(render(rep))
    print(f"wrote {a.out.with_suffix('.md')} ({rep['summary']['cases']} cases, {rep['summary']['specialists']} specialists)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
