"""Deterministic core of #22: the stamp rule and fallback comments (pure Python, no model).

Stamp rule (plan.md 13, WP-B):
- wrong product                                         -> rejected
- any mandatory deviation or missing item                -> revise_and_resubmit
- only non-mandatory (minor) deviations or missing items -> approved_as_noted
- no deviations and nothing missing                      -> approved
An item's `mandatory` flag comes from #21; when it is null the item counts as mandatory unless its note says the
requirement is advisory or optional.
"""
from __future__ import annotations

import re
from typing import Any

ADVISORY_RE = re.compile(r"\b(advisory|optional)\b", re.I)
NUM_RE = re.compile(r"\d+(?:[.,]\d+)*")


def is_mandatory(item: Any) -> bool:
    """True when a compliance item (model or dict) is a mandatory requirement."""
    get = item.get if isinstance(item, dict) else lambda k, d=None: getattr(item, k, d)
    flag = get("mandatory", None)
    if flag is not None:
        return bool(flag)
    return not ADVISORY_RE.search(get("note", None) or "")


def stamp_for(items: list[Any], wrong_product: bool) -> str:
    """Review stamp for a list of compliance items (see the module docstring)."""
    if wrong_product:
        return "rejected"
    bad = [i for i in items if _status(i) in ("deviates", "missing")]
    if not bad:
        return "approved"
    if any(is_mandatory(i) for i in bad):
        return "revise_and_resubmit"
    return "approved_as_noted"


def _status(item: Any) -> str:
    return item.get("status") if isinstance(item, dict) else item.status


def _val(item: Any, name: str) -> str | None:
    return item.get(name) if isinstance(item, dict) else getattr(item, name, None)


def label(item: Any) -> str:
    """Short name of the requirement for a comment: parameter, else section ref, else req id."""
    return _val(item, "parameter") or _val(item, "section_ref") or _val(item, "req_id") or "requirement"


def template_comment(item: Any) -> str:
    """A plain comment built only from the item's own fields (no numbers beyond the item's)."""
    name, spec, sub, note = label(item), _val(item, "spec_value"), _val(item, "submitted_value"), _val(item, "note")
    if _status(item) == "missing":
        base = f"{name}: not found in the submittal" + (f" (specification requires {spec})" if spec else "")
        return base + ". Provide the information and resubmit."
    base = f"{name}: does not meet the specification"
    if spec and sub:
        base += f" (required {spec}; submitted {sub})"
    elif spec:
        base += f" (required {spec})"
    suffix = " Correct or justify the deviation." if is_mandatory(item) else " Noted as a minor deviation."
    return base + "." + suffix + (f" {note}" if note and len(note) < 160 else "")


def comment_is_safe(comment: str, item: Any) -> bool:
    """A model-written comment is kept only when every number in it comes from the item itself."""
    allowed = " ".join(str(_val(item, k) or "") for k in
                       ("req_id", "section_ref", "parameter", "spec_value", "submitted_value", "note"))
    have = {n.replace(",", "") for n in NUM_RE.findall(allowed)}
    return all(n.replace(",", "") in have for n in NUM_RE.findall(comment)) and 0 < len(comment) <= 600
