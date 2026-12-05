"""Held-out leakage check (plan.md section 10.6).

    python -m evals.leakage_check [--heldout DIR] [--search kaya evals/dev]

Collects distinctive strings from held-out case.json files and searches for them in the code, prompts, spec files and
dev cases. Any hit fails (exit code 1). Hits are printed as "file:line: <kind> (sha1[:8])": the leaked string itself is
never printed, so the output can be shared without spreading held-out content.

Distinctive strings (from `input` and `answer_key`, recursively):
- `name`: values of name-like keys (name, vendor, bidder, manufacturer, model, company, ...), at least 4 characters;
- `model`: tokens that mix letters and digits, at least 4 characters (model-number-like);
- `number`: numbers with 4 or more digits. Excluded on purpose, because they appear everywhere (configs, standard
  citations, UFGS boilerplate) and would drown real hits in noise: four-digit years 1950-2100 and round numbers
  (multiples of 100, e.g. 6000, 10,000);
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
             "company", "supplier", "matched_name", "recommended_bidder"}
SKIP_KEYS = {"case_id", "specialist", "split", "kind", "provenance", "notes", "path", "source_id"}
STOPLIST = {"utf-8", "utf8", "sha1", "sha256", "iso-8601", "x86_64", "none", "null", "true", "false", "n/a",
            "unknown", "usd", "test", "sample"}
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

    def __str__(self) -> str:
        return f"{self.file}:{self.line}: {self.kind} ({self.digest})"


def _digest(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:8]


def _is_year(digits: str) -> bool:
    return len(digits) == 4 and 1950 <= int(digits) <= 2100


def _generic_number(digits: str) -> bool:
    """Years and round numbers (multiples of 100) are too common to signal leakage."""
    return _is_year(digits) or int(digits) % 100 == 0


_GENERIC_TOKEN = re.compile(r"^(sd-\d{2}|p\d{2}|.*_.*)$")  # SD codes, P10/P50/P90, snake_case field names


def _from_string(s: str, key: str | None, out: dict[str, str]) -> None:
    text = s.strip()
    low = text.lower()
    if not text or low in STOPLIST:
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
    for num in _NUM_RE.findall(text):
        digits = re.sub(r"\D", "", num.split(".")[0])
        if len(digits) >= 4 and not _generic_number(digits):
            out.setdefault(num.lower(), "number")


def _walk(obj: Any, key: str | None, out: dict[str, str]) -> None:
    if key in SKIP_KEYS:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            _walk(v, str(k).lower(), out)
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


def _bounded(needle: str, line: str) -> bool:
    """For short tokens, require that the match is not part of a longer alphanumeric token."""
    for m in re.finditer(re.escape(needle), line):
        before = line[m.start() - 1] if m.start() > 0 else " "
        after = line[m.end()] if m.end() < len(line) else " "
        if not before.isalnum() and not after.isalnum():
            return True
    return False


def check(heldout_dir: Path | str, roots: list[Path | str]) -> list[Hit]:
    """Search the roots for distinctive held-out strings and return every hit (strings are reported as hashes)."""
    _, needles = collect(Path(heldout_dir))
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
                low = line.lower()
                for needle, kind in needles.items():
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
    print(f"{n} held-out cases, {len(needles)} distinctive strings, {len(hits)} hits in {' '.join(a.search)}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
