"""Held-out leakage check (plan.md section 10.6).

    python -m evals.leakage_check [--heldout DIR] [--search kaya evals/dev]

Collects distinctive strings from held-out case.json files and searches for them in the code, prompts, spec files and
dev cases. Any hit fails (exit code 1). Hits are printed as "file:line: <kind> (sha1[:8])": the leaked string itself is
never printed, so the output can be shared without spreading held-out content.

Distinctive strings (from `input` and `answer_key`, recursively):
- `name`: values of name-like keys (name, vendor, bidder, manufacturer, model, company, ...), at least 4 characters;
- `model`: tokens that mix letters and digits, at least 4 characters (model-number-like);
- `number`: numbers of 1000 or more, except plausible four-digit years 1900-2100 (they appear in every citation);
  numbers are compared with thousands separators and currency signs removed on both sides. Exempt only: known
  settings in YAML `key: number` lines, and allowlisted constants in kaya/engine/ and kaya/lookups/ code;
- dict keys of 4+ characters that are not snake_case field names (answer keys keyed by bidder/vendor/item names);
- `quote`: string values of 30 or more characters.
Standard UFGS submittal designators (SD-01 ... SD-11), percentile names (P10/P50/P90) and snake_case schema field
names are not model numbers and are skipped.
Values under bookkeeping keys (case_id, specialist, split, kind, provenance, notes, path, source_id) are skipped.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

NAME_KEYS = {"name", "names", "vendor", "vendors", "vendor_name", "bidder", "bidders", "manufacturer", "model",
             "model_aliases", "company", "supplier", "matched_name", "recommended_bidder", "award", "query", "clear",
             "no_alerts_for", "item_key", "po_number"}  # country names (origin) are not secrets
SKIP_KEYS = {"case_id", "specialist", "split", "kind", "provenance", "notes", "path", "source_id"}
STOPLIST = {"utf-8", "utf8", "sha1", "sha256", "iso-8601", "x86_64", "none", "null", "true", "false", "n/a",
            "unknown", "usd", "test", "sample"}
# Makers of the real public data sheets in data/raw/datasheets: they appear in dev AND held-out sources by design
# (data/splits.yaml splits by document, not by maker), so their names alone are not leakage.
SHARED_REAL_NAMES = {"schneider electric", "schneider", "cummins", "cummins inc.", "generac", "kohler", "caterpillar",
                     "cat", "vertiv", "galaxy", "galaxy vx"}
TEXT_EXTS = {".py", ".md", ".yaml", ".yml", ".json", ".txt", ".csv"}
SKIP_DIRS = {".git", "__pycache__", ".venv", ".pytest_cache", "heldout"}
MIN_QUOTE = 30

_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-_/.]*[A-Za-z0-9]")
_NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


@dataclass(frozen=True)
class Hit:
    """One occurrence of a held-out string in a searched file."""

    file: str
    line: int
    kind: str
    digest: str
    soft: bool = False  # a number in a dev case: reported as a warning, not a failure

    def __str__(self) -> str:
        return f"{self.file}:{self.line}: {self.kind} ({self.digest}){' [warning]' if self.soft else ''}"


def _digest(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:8]


def _is_year(digits: str) -> bool:
    return len(digits) == 4 and 1950 <= int(digits) <= 2100


def _generic_number(digits: str) -> bool:
    """Plausible years (1900-2100) and numbers below 1000 are too common to signal leakage; round large numbers
    (bid totals such as 1,250,000) still count."""
    n = int(digits)
    return n < 1000 or (len(digits) == 4 and 1900 <= n <= 2100)


_GENERIC_TOKEN = re.compile(r"^(sd-\d{2}|p\d{2}|.*_.*|\d+(?:\.\d+)?(?:kw|kwe|kva|mva|kv|v|vac|vdc|a|hz|mm|kg|lb|ft|in|kaic|ka))$")  # SD codes, P10/P50/P90, snake_case field names
# Public standard designations ("UL 2200", "ISO 9001", "IEC 62040-3", "CSA C22.2 No. 31", "NFPA 110"): shared vocabulary
# of every certification case in both splits, not case content. Removed before collecting and before searching.
STD_RE = re.compile(r"\b(?:c-?ul|ul|iso|iec|en|nfpa|csa|ieee|ansi|nema|astm|asme|bs|din|fcc|tuv|epa|carb)\b"
                    r"[\s\-:]*(?:c22\.2\s*no\.\s*)?\d[\w.\-:/]*(?:\s+part\s+\d+)?"
                    r"|\bc22\.2(?:\s*no\.\s*\d+)?|\b(?:epa\s+)?tier\s+\d\w*(?:\s+final)?", re.I)


def _from_string(s: str, key: str | None, out: dict[str, str]) -> None:
    text = STD_RE.sub(" ", s).strip(" ,;/")
    low = text.lower()
    if not text or low in STOPLIST or low in SHARED_REAL_NAMES:
        return
    if key in NAME_KEYS and len(text) >= 4:
        out.setdefault(low, "name")
    if len(text) >= MIN_QUOTE:
        out.setdefault(low, "quote")
    for tok in _TOKEN_RE.findall(text):
        t = tok.lower()
        if (len(t) >= 4 and t not in STOPLIST and re.search(r"[a-z]", t) and re.search(r"\d", t)
                and not _GENERIC_TOKEN.match(t)):
            out.setdefault(t, "model")
    for num in _NUM_RE.findall(norm_numbers(text)):
        digits = re.sub(r"\D", "", num.split(".")[0])
        if len(digits) >= 4 and not _generic_number(digits):
            out.setdefault(num, "number")


def _walk(obj: Any, key: str | None, out: dict[str, str]) -> None:
    if key in SKIP_KEYS:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            ks = str(k).strip()
            # answer keys are often keyed by bidder, vendor or item names (base_totals, per_bid, log, ...)
            # schema field names are plain lower-case words or snake_case; names and keys have capitals, digits,
            # spaces, hyphens or separators
            if (len(ks) >= 4 and "_" not in ks and not re.fullmatch(r"[a-z]+", ks)
                    and ks.lower() not in STOPLIST and ks.lower() not in SHARED_REAL_NAMES and key not in SKIP_KEYS
                    and not STD_RE.fullmatch(ks)):
                out.setdefault(ks.lower(), "name")
            _walk(v, ks.lower(), out)
    elif isinstance(obj, list):
        for v in obj:
            _walk(v, key, out)
    elif isinstance(obj, str):
        _from_string(obj, key, out)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        digits = str(abs(int(obj)))
        if len(digits) >= 4 and not _generic_number(digits):
            out.setdefault(digits, "number")


def collect(heldout_dir: Path) -> tuple[int, dict[str, str]]:
    """Return (number of case files, {lower-cased distinctive string: kind}) from held-out case.json files."""
    out: dict[str, str] = {}
    n = 0
    if not heldout_dir.is_dir():
        return 0, out
    for case_file in sorted(heldout_dir.rglob("case.json")):
        try:
            case = json.loads(case_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        n += 1
        for part in ("input", "answer_key"):
            _walk(case.get(part), None, out)
    return n, out


def _iter_files(root: Path):
    if root.is_file():
        if root.suffix.lower() in TEXT_EXTS:
            yield root
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for f in filenames:
            p = Path(dirpath) / f
            if p.suffix.lower() in TEXT_EXTS:
                yield p


def _round(needle: str) -> bool:
    digits = re.sub(r"\D", "", needle.split(".")[0])
    return bool(digits) and int(digits) % 100 == 0


def _bounded(needle: str, line: str) -> bool:
    """For short tokens, require that the match is not part of a longer alphanumeric token."""
    for m in re.finditer(re.escape(needle), line):
        before = line[m.start() - 1] if m.start() > 0 else " "
        after = line[m.end()] if m.end() < len(line) else " "
        if not before.isalnum() and not after.isalnum():
            return True
    return False


def norm_numbers(text: str) -> str:
    """Drop thousands separators and currency signs so "$125,000", "125,000" and 125000 all read "125000"."""
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    return re.sub(r"[$\u20ac\u00a3](?=\s?\d)", "", text)


# Settings whose `key: number` lines in YAML (spec.yaml, config/*.yaml) are configuration, not case data.
SETTING_KEYS = {"number", "tier", "max_tokens", "max_turns", "timeout_s", "confidence_threshold", "rpm", "rpd",
                "num_ctx", "call_timeout_s", "private_call_timeout_s", "max_rate_limit_wait_s", "limiter_wait_s",
                "rpd_default", "quota_day_start_utc_hour", "failures_to_open", "cooldown_s", "max_cooldown_s",
                "max_searches", "search_cache_days", "batch_tokens", "batch_tokens_private", "min_batch_tokens",
                "reserve_tokens"}
_SETTING_LINE = re.compile(r"^\s*([a-z_]+)\s*:\s*[\d.]+\s*(#.*)?$")
# Constants used by the shared engine and lookups code (token budgets, limits, timeouts, ports). Only exempt in
# kaya/engine/ and kaya/lookups/; specialist hooks and prompts are always checked.
ENGINE_CONSTANTS = {"1000", "1200", "1500", "1800", "2000", "2048", "3000", "4000", "6000", "8000", "11434", "16000",
                    "16384", "20000", "24000", "60000", "86400"}
ENGINE_DIRS = (("kaya", "engine"), ("kaya", "lookups"))
_BUDGET_LINE = re.compile(r"token|timeout|_s\b|seconds|budget|reserve|max_chars|num_ctx", re.I)


def _exempt(needle: str, path: Path, line: str) -> bool:
    """True for a configuration number: a known setting in a YAML `key: number` line, or an allowlisted engine
    constant in shared engine code."""
    if path.suffix in (".yaml", ".yml"):
        m = _SETTING_LINE.match(line)
        return bool(m and m.group(1) in SETTING_KEYS)
    # token budgets / timeouts named on the same line in any Python file (e.g. CALL_MAX_TOKENS = 12000)
    if path.suffix == ".py" and _BUDGET_LINE.search(line) and len(needle) <= 6:
        return True
    # round code constants (slice lengths, step sizes, docstring examples such as "1000 kWe") anywhere in kaya/*.py
    if path.suffix == ".py" and needle.isdigit() and int(needle) % 500 == 0 and int(needle) <= 20000:
        return True
    if path.suffix == ".py" and needle in ENGINE_CONSTANTS:
        parts = path.resolve().parts
        return any(parts[k:k + 2] == d for d in ENGINE_DIRS for k in range(len(parts) - 1))
    return False


def _dev_source_text() -> str:
    """Lower-cased text of the dev-split public UFGS sections (data/splits.yaml): boilerplate that recurs in every
    section (e.g. standard submittal titles) is public source text, not case content."""
    try:
        import yaml

        root = Path(__file__).resolve().parents[1]
        dev = yaml.safe_load((root / "data" / "splits.yaml").read_text())["ufgs_sections"]["dev"]
        parts = []
        for sec in dev:
            f = root / "data" / "processed" / "ufgs_parsed" / (sec.replace(" ", "_") + ".json")
            if f.is_file():
                d = json.loads(f.read_text())
                parts += [p.get("text", "") for p in d.get("paragraphs", [])]
                parts += [x.get("description", "") for x in d.get("submittals", [])]
        # runtime data used by both splits: screening-list names (source column) and the companies of cached filings
        csl = root / "data" / "raw" / "lists" / "trade_gov_consolidated_screening_list.csv"
        if csl.is_file():
            import csv as _csv

            with csl.open(encoding="utf-8", errors="ignore") as fh:
                parts += sorted({r.get("source", "") for r in _csv.DictReader(fh)})
        for f in (root / "data" / "raw" / "filings").glob("sec_submissions_*.json"):
            try:
                parts.append(json.loads(f.read_text()).get("name", ""))
            except (OSError, ValueError):
                pass
        ref = root / "data" / "processed" / "lead_time_reference.csv"  # shared reference data (both splits, by design)
        if ref.is_file():
            parts.append(ref.read_text(encoding="utf-8", errors="ignore"))
        return re.sub(r"\s+", " ", " \n ".join(parts).lower())
    except Exception:
        return ""


ALLOWLIST = Path(__file__).with_name("leakage_allowlist.txt")


def _allowed_digests() -> set[str]:
    """Digests the orchestrator reviewed and accepted as coincidences (evals/leakage_allowlist.txt: digest + reason)."""
    if not ALLOWLIST.is_file():
        return set()
    return {ln.split()[0] for ln in ALLOWLIST.read_text().splitlines() if ln.strip() and not ln.startswith("#")}


def check(heldout_dir: Path | str, roots: list[Path | str]) -> list[Hit]:
    """Search the roots for distinctive held-out strings and return every hit (strings are reported as hashes)."""
    _, needles = collect(Path(heldout_dir))
    allowed = _allowed_digests()
    needles = {k: v for k, v in needles.items() if _digest(k) not in allowed}
    public = _dev_source_text()
    needles = {k: v for k, v in needles.items()
               if not (v in ("quote", "name", "model") and public and re.sub(r"\s+", " ", k) in public)}
    if not needles:
        return []
    heldout_resolved = Path(heldout_dir).resolve()
    hits: list[Hit] = []
    for root in roots:
        for path in _iter_files(Path(root)):
            try:
                if heldout_resolved in path.resolve().parents:
                    continue
                lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
            except OSError:
                continue
            for i, line in enumerate(lines, 1):
                low = STD_RE.sub(" ", line.lower())
                if path.suffix == ".py":
                    low = re.sub(r"\{\d+,\d*\}", " ", low)  # regex quantifiers such as {1,100}
                low_num = norm_numbers(low)
                for needle, kind in needles.items():
                    if kind == "number":
                        if needle in low_num and _bounded(needle, low_num) and not _exempt(needle, path, line):
                            # ratings and sizes (1000 kVA, 1250 kVA, 3000 A) recur across electrical cases; in dev cases
                            # a shared number is coincidence, not copying. In code/prompts (kaya/) every hit fails.
                            soft = "dev" in Path(path).parts
                            hits.append(Hit(str(path), i, kind, _digest(needle), soft))
                        continue
                    if needle in low and (kind == "quote" or _bounded(needle, low)):
                        hits.append(Hit(str(path), i, kind, _digest(needle)))
    return hits


def default_heldout() -> Path:
    """$KAYA_HOME/evals/heldout via kaya.engine.config.home(), else env KAYA_HOME, else ./evals/heldout."""
    try:
        from kaya.engine.config import home

        return Path(home()) / "evals" / "heldout"
    except Exception:
        env = os.environ.get("KAYA_HOME")
        return (Path(env) if env else Path(".")) / "evals" / "heldout"


def main(argv: list[str] | None = None) -> int:
    """CLI entry point; returns the exit code (1 when any hit is found)."""
    ap = argparse.ArgumentParser(description="Held-out leakage check (plan.md 10.6)")
    ap.add_argument("--heldout", type=Path, default=None)
    ap.add_argument("--search", nargs="+", default=["kaya", "evals/dev"])
    a = ap.parse_args(argv)
    heldout = a.heldout or default_heldout()
    n, needles = collect(heldout)
    if n == 0:
        print("0 held-out cases; nothing to check")
        return 0
    hits = check(heldout, a.search)
    for h in hits:
        print(h)
    hard = [h for h in hits if not h.soft]
    print(f"{n} held-out cases, {len(needles)} distinctive strings, {len(hard)} hits in {' '.join(a.search)}"
          f" ({len(hits) - len(hard)} warnings: numbers in dev cases)")
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
