"""Confidence calibration on DEV results (plan.md 10.7).

For each active specialist, choose the `confidence_threshold` that maximises accuracy on the answered dev cases
(confidence >= threshold) while still answering at least 60% of them; ties go to the lowest threshold (more answers). Specialists with fewer than MIN_N non-trap dev cases keep their
threshold (too little signal); a case is correct when its primary metric is >= CORRECT_AT.
Writes the threshold into the specialist's spec.yaml, evals/results/calibration.json and an accuracy-per-confidence-band
chart evals/results/calibration.png.

    python -m evals.calibrate [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from kaya.engine import config, registry

CANDIDATES = [round(0.40 + 0.05 * i, 2) for i in range(11)]  # 0.40 .. 0.90
MIN_ANSWERED = 0.60
MIN_N = 5  # with fewer non-trap dev cases the rule has no signal: keep the current threshold (decision, STATUS 30)
CORRECT_AT = 0.8  # a case counts as correct when its primary metric is at least this
BANDS = [(0.0, 0.3), (0.3, 0.5), (0.5, 0.7), (0.7, 0.85), (0.85, 1.01)]
ROOT = Path(__file__).resolve().parents[1]


def dev_records(spec_id: str) -> list[dict]:
    """Stored dev results of one specialist (cloud profile), non-trap cases only, failed runs excluded."""
    d = config.runs_dir() / "eval" / "dev" / "cloud" / spec_id
    out = []
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        rec = json.loads(f.read_text())
        env = rec.get("envelope", {})
        if env.get("status") == "failed" or rec.get("common", {}).get("trap"):
            continue
        prim = rec.get("score", {}).get("primary")
        out.append({"conf": float(env.get("confidence") or 0.0), "correct": prim is not None and prim >= CORRECT_AT})
    return out


def choose(recs: list[dict], current: float) -> tuple[float, dict]:
    """Best threshold by the 10.7 rule; keeps the current one when there are no usable records."""
    if len(recs) < MIN_N:
        return current, {"n": len(recs), "note": f"fewer than {MIN_N} non-trap dev cases; threshold unchanged"}
    best = None
    for t in CANDIDATES:
        ans = [r for r in recs if r["conf"] >= t]
        if len(ans) < MIN_ANSWERED * len(recs):
            continue
        acc = sum(r["correct"] for r in ans) / len(ans) if ans else 0.0
        if best is None or acc > best[1] + 1e-9:
            best = (t, acc, len(ans))
    if best is None:
        return current, {"n": len(recs), "note": "no threshold answers 60%; unchanged"}
    return best[0], {"n": len(recs), "answered": best[2], "accuracy_answered": round(best[1], 3)}


def write_threshold(spec_id: str, t: float) -> None:
    p = ROOT / "kaya" / "specialists" / spec_id / "spec.yaml"
    text = p.read_text()
    p.write_text(re.sub(r"(?m)^confidence_threshold:.*$", f"confidence_threshold: {t:.2f}  # calibrated on dev "
                        "(plan 10.7)", text))


def chart(all_recs: list[dict], path: Path) -> list[dict]:
    """Accuracy per confidence band over all dev cases of all specialists."""
    rows = []
    for lo, hi in BANDS:
        b = [r for r in all_recs if lo <= r["conf"] < hi]
        rows.append({"band": f"{lo:.2f}-{min(hi, 1.0):.2f}", "n": len(b),
                     "accuracy": round(sum(r["correct"] for r in b) / len(b), 3) if b else None})
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6, 3.5))
    xs = [r["band"] for r in rows]
    ax.bar(xs, [r["accuracy"] or 0 for r in rows], color="#4C78A8")
    for i, r in enumerate(rows):
        ax.text(i, (r["accuracy"] or 0) + 0.02, f"n={r['n']}", ha="center", fontsize=8)
    ax.set_ylim(0, 1.15)
    ax.set_xlabel("envelope confidence")
    ax.set_ylabel("share of dev cases passed")
    ax.set_title("Accuracy per confidence band (dev, non-trap)")
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    out, everything = {}, []
    for spec in registry.active_specs():
        recs = dev_records(spec.id)
        everything += recs
        t, info = choose(recs, float(spec.confidence_threshold))
        out[spec.id] = {"threshold": t, "previous": float(spec.confidence_threshold), **info}
        if not a.dry_run and "note" not in info:
            write_threshold(spec.id, t)
        print(f"{spec.id:<32} {spec.confidence_threshold} -> {t}  {info}")
    res = ROOT / "evals" / "results"
    res.mkdir(parents=True, exist_ok=True)
    bands = chart(everything, res / "calibration.png")
    (res / "calibration.json").write_text(json.dumps({"rule": "max accuracy (primary >= 0.8) on answered dev cases with >= 60% "
                                                     "answered; ties -> lowest; < 5 non-trap cases -> unchanged", "specialists": out, "bands": bands},
                                                    indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
