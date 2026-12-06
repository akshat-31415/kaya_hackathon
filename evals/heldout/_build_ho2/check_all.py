"""Check all WP-HO2 held-out cases. Usage: check_all.py <models_root>   (a dir that holds kaya/specialists/*/models.py)
Checks: Input validates; docs exist; every seeded fact string is in the rendered document text; answer_key has the
required fields (evals/ANSWER_KEYS.md) and expected_status; >= 1 trap per specialist; case counts. Prints counts only."""
import importlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
models_root = sys.argv[1] if len(sys.argv) > 1 else "."
sys.path.insert(0, models_root)
from common import ABBREV, HELD, norm, text_of  # noqa: E402

REQUIRED = {
    "spec_requirements_extractor": ["section_number", "requirements"],
    "submittal_register_builder": ["submittals"],
    "procurement_log_builder": ["log"],
    "sanctions_debarment_screen": ["matches", "clear"],
    "rfq_package_drafter": ["mandatory_req_ids"],
    "bid_exclusions_extractor": ["bidder", "items"],
    "bid_math_checker": ["errors"],
    "commercial_terms_reviewer": ["risky_clauses"],
    "submittal_review_drafter": ["stamp", "must_comment_req_ids"],
    "quote_po_reconciler": ["mismatches"],
    "equipment_schedule_extractor": ["items"],
    "certification_check": ["certs"],
    "country_of_origin_check": ["origin"],
    "bidder_question_responder": ["needs_addendum"],
    "addenda_ack_checker": ["per_bid"],
    "award_memo_writer": ["recommended_bidder"],
    "negotiation_brief": ["bidders", "rubric"],
    "delivery_document_matcher": ["lines"],
    "invoice_three_way_match": ["discrepancy_kinds", "approve"],
    "supplier_risk_monitor": ["no_alerts_for"],
}
EXPECT_N = {s: (5 if s in list(ABBREV)[:10] else 3) for s in ABBREV}
ITEM_FIELDS = {
    "spec_requirements_extractor": ("requirements", ["section_ref", "parameter", "value", "unit"]),
    "submittal_register_builder": ("submittals", ["spec_section", "sd_type", "description"]),
    "procurement_log_builder": None,
    "sanctions_debarment_screen": ("matches", ["query", "matched_name"]),
    "bid_exclusions_extractor": ("items", ["type", "text_contains"]),
    "bid_math_checker": ("errors", ["bidder", "line_no", "kind"]),
    "commercial_terms_reviewer": ("risky_clauses", ["topic", "risk"]),
    "quote_po_reconciler": ("mismatches", ["field"]),
    "equipment_schedule_extractor": ("items", ["description_contains"]),
    "delivery_document_matcher": ("lines", ["doc_line", "po_number", "po_line", "status"]),
}


def strip(s: str, suffix: str) -> str:
    if suffix.lower() == ".sec":
        s = re.sub(r"<[^>]+>", "", s)
    return s


def main() -> int:
    problems: list[str] = []
    counts = {}
    for spec, ab in ABBREV.items():
        sd = HELD / spec
        cases = sorted(p for p in sd.glob(f"{ab}_ho_*") if (p / "case.json").exists()) if sd.exists() else []
        mod = importlib.import_module(f"kaya.specialists.{spec}.models")
        traps = 0
        for cd in cases:
            c = json.loads((cd / "case.json").read_text())
            cid = c["case_id"]
            for f in ["case_id", "specialist", "split", "kind", "input", "answer_key", "provenance", "notes"]:
                if f not in c:
                    problems.append(f"{cid}: missing {f}")
            if c.get("split") != "heldout" or c.get("specialist") != spec or cid != cd.name:
                problems.append(f"{cid}: header mismatch")
            try:
                mod.Input.model_validate(c["input"])
            except Exception as e:  # noqa: BLE001
                problems.append(f"{cid}: Input invalid: {str(e)[:200]}")
            ak = c["answer_key"]
            if "expected_status" not in ak:
                problems.append(f"{cid}: no expected_status")
            for f in REQUIRED[spec]:
                if f not in ak:
                    problems.append(f"{cid}: key missing {f}")
            it = ITEM_FIELDS.get(spec)
            if it and it[0] in ak:
                for row in ak[it[0]]:
                    for f in it[1]:
                        if f not in row:
                            problems.append(f"{cid}: key row missing {f}")
                            break
            if c.get("trap") != (c["kind"] == "trap"):
                problems.append(f"{cid}: trap flag does not match kind")
            if c["kind"] == "trap":
                traps += 1
                es = ak["expected_status"]
                es = [es] if isinstance(es, str) else es
                if not set(es) <= {"needs_review", "not_found"}:
                    problems.append(f"{cid}: trap with non-trap status {es}")
            else:
                es = ak["expected_status"]
                es = [es] if isinstance(es, str) else es
                if "needs_review" in es and "ok" not in es:
                    problems.append(f"{cid}: non-trap expects only needs_review")
            # doc paths in the input
            def walk(o):
                if isinstance(o, dict):
                    for k, v in o.items():
                        if k == "path" and isinstance(v, str):
                            yield v
                        else:
                            yield from walk(v)
                elif isinstance(o, list):
                    for v in o:
                        yield from walk(v)
            paths = list(walk(c["input"]))
            for p in paths:
                if not (cd / p).exists():
                    problems.append(f"{cid}: missing doc {p}")
            # seeded facts
            for sf in c["provenance"].get("seeded_facts", []):
                dp = cd / sf["doc"]
                if not dp.exists():
                    problems.append(f"{cid}: seeded doc missing {sf['doc']}")
                    continue
                t = norm(strip(text_of(dp), dp.suffix))
                if norm(sf["text"]) not in t:
                    problems.append(f"{cid}: seeded fact not in {sf['doc']}: {sf['text'][:50]!r}")
            for af in c["provenance"].get("absent_facts", []):
                for dp in (cd / "docs").glob("*"):
                    if norm(af) in norm(strip(text_of(dp), dp.suffix)):
                        problems.append(f"{cid}: absent fact present in {dp.name}: {af!r}")
            # sanctions: every query is an input name
            if spec == "sanctions_debarment_screen":
                names_in = set(c["input"]["names"])
                for m in ak["matches"]:
                    if m["query"] not in names_in:
                        problems.append(f"{cid}: match query not in input names")
                for q in ak["clear"]:
                    if q not in names_in:
                        problems.append(f"{cid}: clear name not in input names")
            # synthetic docs carry the footer
            if "synthetic" in c["kind"] or c["kind"] in ("seeded", "trap"):
                for dp in (cd / "docs").glob("*") if (cd / "docs").exists() else []:
                    if dp.suffix.lower() in (".pdf", ".xlsx", ".json") and not str(c["provenance"].get("sources", "")).count("datasheets") \
                            and not str(c["provenance"].get("sources", "")).count("specs") and dp.suffix.lower() != ".sec":
                        if norm("Synthetic test document, Kaya hackathon") not in norm(text_of(dp)):
                            problems.append(f"{cid}: footer missing in {dp.name}")
            for af in c["provenance"].get("absent_facts", []):
                for dp in (cd / "docs").glob("*"):
                    if norm(af) in norm(strip(text_of(dp), dp.suffix)):
                        problems.append(f"{cid}: absent fact present in {dp.name}: {af!r}")
            if spec == "sanctions_debarment_screen":
                names_in = set(c["input"]["names"])
                for m in ak["matches"]:
                    if m["query"] not in names_in:
                        problems.append(f"{cid}: match query not in input names")
                for q in ak["clear"]:
                    if q not in names_in:
                        problems.append(f"{cid}: clear name not in input names")
            srcs = str(c["provenance"].get("sources", ""))
            if c["kind"] in ("synthetic", "seeded", "trap") and "datasheets" not in srcs and "specs" not in srcs and "ufgs" not in srcs:
                for dp in (cd / "docs").glob("*") if (cd / "docs").exists() else []:
                    if dp.suffix.lower() in (".pdf", ".xlsx", ".json", ".png") and "synthetic test document, kaya hackathon" not in norm(text_of(dp)):
                        problems.append(f"{cid}: footer missing in {dp.name}")
            # every doc carries the synthetic footer unless it is a real source
            for p in (cd / "docs").glob("*") if (cd / "docs").exists() else []:
                if p.suffix.lower() in (".pdf", ".xlsx", ".txt", ".json", ".csv") and not c["provenance"].get("real_docs_ok") \
                        and "synthetic" in c["kind"] + c["provenance"].get("doc_kind", "synthetic"):
                    pass
            # key-value presence for the spec extractor
            if spec == "spec_requirements_extractor" and c["kind"] != "trap":
                dp = cd / (paths[0])
                t = norm(strip(text_of(dp), dp.suffix))
                t2 = t.replace("−", "-")
                miss = [r["value"] for r in ak["requirements"] if r["value"] and norm(str(r["value"])).replace("(", "") not in t2.replace("(", "")]
                if miss and dp.suffix.lower() != ".pdf":
                    problems.append(f"{cid}: key values not in doc: {miss[:3]}")
                elif miss:
                    problems.append(f"{cid}: (pdf) key values not found in extracted text: {len(miss)} e.g. {miss[:3]}")
        counts[spec] = (len(cases), traps)
        if len(cases) != EXPECT_N[spec]:
            problems.append(f"{spec}: {len(cases)} cases, expected {EXPECT_N[spec]}")
        if cases and traps < 1:
            problems.append(f"{spec}: no trap case")
    total = sum(n for n, _ in counts.values())
    print(f"models root: {models_root}")
    for s, (n, t) in counts.items():
        print(f"  {s}: cases={n} traps={t}")
    print(f"total cases: {total}")
    print(f"problems: {len(problems)}")
    for p in problems[:80]:
        print("  -", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
