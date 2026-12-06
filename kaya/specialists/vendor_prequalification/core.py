"""Deterministic core of #7 vendor_prequalification: screening outcomes, the financial rule and the overall rules."""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

STRONG = 95.0
BORDERLINE = 85.0
CHECKS = ("sanctions", "debarment", "safety", "license", "financial", "adverse_news")


def is_debarment_list(list_name: str) -> bool:
    """CSL lists that are debarment or denial lists (State Dept ITAR debarred, BIS Denied Persons)."""
    n = (list_name or "").lower()
    return "debar" in n or "denied persons" in n


def screening_outcome(scores: Iterable[float]) -> str:
    """pass with no score >= 85; flag when the best is 85-95; fail when the best is >= 95 (a strong match)."""
    best = max(scores, default=0.0)
    if best >= STRONG:
        return "fail"
    if best >= BORDERLINE:
        return "flag"
    return "pass"


def financial_outcome(f: dict[str, Any]) -> tuple[str, str]:
    """Outcome and detail from the latest annual figures {revenue, net_income, equity, assets, liabilities, period}.

    flag when net income is negative, equity is not positive, or liabilities exceed 90% of assets; else pass.
    Missing core figures give not_run.
    """
    need = ("net_income", "equity", "assets", "liabilities")
    if any(f.get(k) is None for k in need):
        return "not_run", "the filing data lacks the figures needed (net income, equity, assets, liabilities)"
    problems = []
    if f["net_income"] < 0:
        problems.append("net loss in the latest fiscal year")
    if f["equity"] <= 0:
        problems.append("shareholders' equity is not positive")
    if f["assets"] > 0 and f["liabilities"] / f["assets"] > 0.9:
        problems.append("liabilities exceed 90% of assets")
    ratio = f["liabilities"] / f["assets"] if f["assets"] else float("nan")
    base = (f"fiscal period ending {f.get('period')}: net income {f['net_income']:,.0f}, equity {f['equity']:,.0f}, "
            f"liabilities/assets {ratio:.2f} (computed)")
    if problems:
        return "flag", base + "; " + "; ".join(problems)
    return "pass", base


def overall(rows: list[dict], identified: bool | None = None) -> str:
    """fail if any row fails, flag if any flags; otherwise pass only when at least one check passed.

    `identified` is False when a web lookup found no page naming the vendor: the vendor then cannot pass.
    not_run rows never count as a pass.
    """
    outcomes = [r["outcome"] for r in rows]
    if "fail" in outcomes:
        return "fail"
    if "flag" in outcomes or identified is False:
        return "flag"
    return "pass" if "pass" in outcomes else "flag"


def not_run_count(rows: list[dict]) -> int:
    """Number of rows that did not run."""
    return sum(1 for r in rows if r["outcome"] == "not_run")


def needs_review(rows: list[dict], identified: bool | None = None) -> bool:
    """Two or more not_run checks send the run to a person; so does an unidentified vendor with no fail or flag.

    A listed vendor that no web page names is still a clear answer (fail or flag), so it is not held back.
    """
    flagged = any(r["outcome"] in ("fail", "flag") for r in rows)
    return not_run_count(rows) >= 2 or (identified is False and not flagged)
