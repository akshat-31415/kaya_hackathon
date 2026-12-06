"""Command line: python -m kaya {list,run,serve,eval,demo,quota} [--profile cloud|private] (plan.md 8 item 10)."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def _cmd_list(args: argparse.Namespace) -> int:
    from kaya.engine import registry

    specs = registry.all_specs() if args.all else registry.active_specs()
    for s in specs:
        print(f"{s.number:>2}  {s.id:<32} T{s.tier}  {s.status:<6}  {s.name}")
    print(f"{len(specs)} specialists ({sum(1 for s in specs if s.status == 'active')} active)")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    from kaya.engine.runner import run_specialist

    path = Path(args.input)
    request = json.loads(path.read_text())
    if isinstance(request, dict) and "input" in request and "case_id" in request:
        request = request["input"]  # a case.json works too
    env = run_specialist(args.specialist, request, base_dir=path.parent.resolve())
    text = env.model_dump_json(indent=2)
    if args.out:
        Path(args.out).write_text(text)
        print(f"{env.status} confidence={env.confidence} run_id={env.run_id} -> {args.out}")
    else:
        print(text)
    return 0 if env.status != "failed" else 1


def _cmd_serve(args: argparse.Namespace) -> int:
    from kaya.mcp_server import serve

    serve(args.profile)
    return 0


def _cmd_eval(args: argparse.Namespace) -> int:
    from evals.harness import main as eval_main

    return eval_main(args)


def _cmd_demo(args: argparse.Namespace) -> int:
    try:
        from demo.run_demo import main as demo_main  # written in P3 (WP-INT)
    except ImportError:
        print("demo not built yet (WP-INT writes demo/run_demo.py)", file=sys.stderr)
        return 1
    return demo_main(replay=args.replay)


def _cmd_quota(args: argparse.Namespace) -> int:
    from kaya.engine import config, ledger

    day = ledger.quota_day()
    recs = [r for r in ledger.read_ledger(since_quota_day=day)]
    lim = ledger.limiter_state()
    print(f"Quota day {day} (starts 08:00 UTC). Profile {config.profile()}. Tag {config.ledger_tag()} "
          f"(cap {ledger.tag_cap() or 'none'}).")
    models = lim.get("models", {}) if lim.get("day") == day else {}
    import time

    print("\nModel calls (attempts, failed included):")
    for key, m in sorted(models.items()):
        recent = sum(1 for t in m.get("recent", []) if time.time() - t < 60)
        print(f"  {key:<55} last minute {recent:>3}   today {m.get('today', 0):>5}"
              + (f"   learned daily limit {m['learned_rpd']}" if m.get("learned_rpd") else ""))
    tags = lim.get("tags", {}) if lim.get("day") == day else {}
    if tags:
        print("\nMain-role calls per tag today: " + ", ".join(f"{t}={n}" for t, n in sorted(tags.items())))
    llm_recs = [r for r in recs if r.get("kind") == "llm"]
    ok = [r for r in llm_recs if r.get("status") == "ok"]
    print(f"\nLedger today: {len(llm_recs)} LLM attempts ({len(ok)} ok), "
          f"{sum(r.get('input_tokens') or 0 for r in ok)} input / {sum(r.get('output_tokens') or 0 for r in ok)} "
          f"output tokens, paid-equivalent ${sum(r.get('est_cost_usd') or 0 for r in ok):.4f}")
    by_role: dict[str, int] = {}
    for r in ok:
        k = f"{r.get('tag')}/{r.get('role')}"
        by_role[k] = by_role.get(k, 0) + 1
    if by_role:
        print("  ok calls by tag/role: " + ", ".join(f"{k}={v}" for k, v in sorted(by_role.items())))
    print(f"Web searches this month: tavily {ledger.searches_this_month('tavily')}, ddgs {ledger.searches_this_month('ddgs')}")
    print("\nCircuit breakers:")
    health = ledger.health_state()
    if not health:
        print("  (no state yet)")
    for key, s in sorted(health.items()):
        state = "OPEN" if s.get("open_until", 0) > time.time() else "closed"
        print(f"  {key:<55} {state:<6} failures={s.get('failures', 0)}"
              + (f"  last error: {s.get('last_error', '')[:80]}" if s.get("last_error") else ""))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """The argument parser (shared with tests)."""
    p = argparse.ArgumentParser(prog="python -m kaya", description="Kaya procurement specialists")
    p.add_argument("--profile", choices=["cloud", "private"], help="deployment profile (same as KAYA_PROFILE)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("list", help="list specialists")
    s.add_argument("--all", action="store_true", help="include beta specialists")
    s = sub.add_parser("run", help="run one specialist on an input JSON file")
    s.add_argument("specialist")
    s.add_argument("--input", required=True, help="input JSON (or a case.json)")
    s.add_argument("--out", help="write the envelope here")
    s = sub.add_parser("serve", help="MCP server over stdio")
    s.add_argument("--profile", dest="sub_profile", choices=["cloud", "private"], help="same as the global --profile")
    s = sub.add_parser("eval", help="run evaluation cases and write the scoreboard")
    s.add_argument("--specialist", default="all", help="specialist id or 'all'")
    s.add_argument("--split", default="dev", choices=["dev", "heldout"])
    s.add_argument("--limit", type=int, help="at most N cases per specialist")
    s.add_argument("--tier", type=int, help="only specialists of this tier")
    s.add_argument("--per-specialist", type=int, dest="per_specialist", help="first N cases per specialist")
    s.add_argument("--deadline", help="stop starting new cases after this UTC time (HH:MM[Z] or ISO)")
    s.add_argument("--rerun", action="store_true", help="ignore stored per-case results")
    s.add_argument("--include-beta", action="store_true", default=False, dest="include_beta",
                   help="also evaluate beta specialists (default: active only)")
    s.add_argument("--no-scoreboard", action="store_true", help="do not write evals/results/scoreboard.*")
    s.add_argument("--case", help="run only this case id")
    s.add_argument("--workers", type=int, default=1, help="cases run in parallel worker processes (default 1)")
    s.add_argument("--profile", dest="eval_profile", choices=["cloud", "private"], help="same as the global --profile")
    s = sub.add_parser("demo", help="run the demo chain")
    s.add_argument("--replay", action="store_true", help="replay from demo/cache with no key")
    sub.add_parser("quota", help="show model usage, caps and circuit states")
    return p


def main(argv: list[str] | None = None) -> int:
    """Entry point for python -m kaya."""
    args = build_parser().parse_args(argv)
    profile = args.profile or getattr(args, "eval_profile", None) or getattr(args, "sub_profile", None)
    if profile:
        os.environ["KAYA_PROFILE"] = profile
    from kaya.engine.fake import install_from_env
    from kaya.engine.profile import apply_profile

    apply_profile()
    install_from_env()
    handlers = {"list": _cmd_list, "run": _cmd_run, "serve": _cmd_serve, "eval": _cmd_eval, "demo": _cmd_demo,
                "quota": _cmd_quota}
    return handlers[args.cmd](args)
