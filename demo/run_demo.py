"""Demo chain: data-center electrical package (2 MW generator, UPS, LV switchgear), dev documents only.

Live run (cloud profile, writes the LLM and web cache to demo/cache):  python -m kaya demo
Replay (no key, no network, no cost, reads demo/cache):                python -m kaya demo --replay
Outputs: demo/out/report.html and demo/out/transcript.txt.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CACHE = HERE / "cache"
OUT = HERE / "out"
SCEN = HERE / "scenario"

SPEC_SECTION = "data/processed/ufgs_sec/26 33 53.SEC"  # UPS section: pairs with the UPS data sheet below
UPS_SHEET = "data/raw/datasheets/schneider_galaxy_vx_ups_tech_spec.pdf"
ORDER_DATE = "2027-01-11"
FOOTER = "Synthetic test document, Kaya hackathon"

ITEMS = [  # (description, manufacturer, rating value, rating unit, qty, tag)
    ("Diesel standby generator set, 2000 kW", None, 2000.0, "kW", 1.0, "G-1"),
    ("Uninterruptible power supply, 1000 kW", None, 1000.0, "kW", 2.0, "UPS-1"),
    ("Low-voltage switchgear lineup, 4000 A main bus", None, 4000.0, "A", 1.0, "SWGR-1"),
]


def _key(desc: str) -> str:
    slug = "-".join(desc.lower().replace(",", " ").split()[:3])
    return f"{slug}-{hashlib.sha1(desc.encode()).hexdigest()[:6]}"


def _lines(name: str) -> list[str]:
    return [x.strip() for x in (ROOT / "data/processed" / name).read_text().splitlines() if x.strip()]


# --------------------------------------------------------------------------- environment

def _setup(replay: bool) -> Path:
    """Point the engine at demo/cache (live) or at a throw-away copy of it in offline mode (replay)."""
    runs = Path(tempfile.mkdtemp(prefix="kaya-demo-runs-"))
    os.environ["KAYA_RUNS_DIR"] = str(runs)
    os.environ["KAYA_HOME"] = os.environ.get("KAYA_HOME") or str(ROOT)
    if not replay:
        CACHE.mkdir(parents=True, exist_ok=True)
        os.environ["KAYA_CACHE_DIR"] = str(CACHE)
        return runs
    tmp = Path(tempfile.mkdtemp(prefix="kaya-demo-cache-"))
    if CACHE.is_dir():
        shutil.copytree(CACHE, tmp, dirs_exist_ok=True)
    for p in (tmp / "web" / "search").rglob("*.json"):  # keep search snapshots inside their 7-day freshness window
        try:
            d = json.loads(p.read_text())
            d["ts"] = time.time()
            p.write_text(json.dumps(d))
        except (OSError, ValueError):
            pass
    os.environ.update(KAYA_CACHE_DIR=str(tmp), KAYA_OFFLINE="1", KAYA_NO_DOTENV="1", KAYA_LLM_CACHE="1")
    for k in ("GEMINI_API_KEY", "NVIDIA_API_KEY", "OPENROUTER_API_KEY", "GROQ_API_KEY", "TAVILY_API_KEY"):
        os.environ.pop(k, None)
    from kaya.engine import webtools

    def _no_net(*_a: Any, **_k: Any) -> Any:
        raise webtools.OfflineMode("replay: web content is served from demo/cache snapshots only")

    webtools._search_live = _no_net  # type: ignore[attr-defined]
    webtools._fetch_text = _no_net  # type: ignore[attr-defined]
    return runs


# --------------------------------------------------------------------------- steps

class Step:
    def __init__(self, num: str, specialist: str, title: str, note: str) -> None:
        self.num, self.specialist, self.title, self.note = num, specialist, title, note
        self.env: dict | None = None
        self.skipped: str | None = None
        self.request: dict | None = None


def _run(step: Step, request: dict, base: Path = ROOT) -> dict | None:
    from kaya.engine.runner import run_specialist

    step.request = request
    t0 = time.time()
    env = run_specialist(step.specialist, request, base_dir=base)
    step.env = json.loads(env.model_dump_json())
    print(f"[{step.num}] {step.specialist}: {env.status} conf={env.confidence:.2f} ({time.time() - t0:.0f}s)",
          file=sys.stderr, flush=True)
    return step.env.get("result")


def _chain() -> list[Step]:
    from kaya.engine import registry

    if "bid_leveling" not in {s.id for s in registry.active_specs()}:
        pass  # bid_leveling is not active in this build: the chain skips #15 (noted in the report)
    steps: list[Step] = []
    ctx: dict[str, Any] = {}

    def add(num: str, spec: str, title: str, note: str, fn: Callable[[Step], None]) -> None:
        s = Step(num, spec, title, note)
        steps.append(s)
        try:
            fn(s)
        except Exception as e:  # a broken step must not stop the chain
            s.skipped = f"step raised {type(e).__name__}: {str(e)[:200]}"

    names = _lines("fictional_names_dev.txt")
    people = _lines("fictional_people_dev.txt")

    def s1(s: Step) -> None:
        res = _run(s, {"spec_doc": {"path": SPEC_SECTION}, "focus": "UPS output rating, efficiency, bypass and "
                       "battery requirements"})
        reqs = [r for r in (res or {}).get("requirements", []) if r.get("value") and r.get("comparator") != "text"]
        ctx["reqs"] = [dict(r, evidence_id=None) for r in reqs[:8]]

    def s6(s: Step) -> None:
        res = _run(s, {"need": "low-voltage switchgear manufacturers for data centers",
                       "category": "low-voltage switchgear", "region": "United States", "k": 5})
        ctx["found"] = [v for v in (res or {}).get("vendors", [])]

    def s7a(s: Step) -> None:
        _run(s, {"vendor": {"name": names[0], "country": "US"}})

    def s7b(s: Step) -> None:
        found = ctx.get("found") or []
        if not found:
            s.skipped = "vendor_discovery returned no vendor to pre-qualify"
            return
        v = found[0]
        _run(s, {"vendor": {"name": v["name"], "website": v.get("website")}, "checks": ["sanctions", "debarment"]})

    scope = [("Low-voltage switchgear lineup, main-tie-main", 1, "LS", 205000.0),
             ("Draw-out feeder breakers", 12, "EA", 5000.0), ("Ground-fault protection on main breakers", 1, "LS", 9000.0),
             ("Metering and power monitoring package", 1, "LS", 14500.0),
             ("Witnessed factory acceptance test", 1, "LS", 7300.0),
             ("Seismic certification and anchorage", 1, "LS", 8600.0)]

    def write_bids() -> list[str]:
        import openpyxl

        d = SCEN / "bids"
        d.mkdir(exist_ok=True)
        plan = [(names[4], 1.00, None, "Pricing includes every item in the request."),
                (names[5], 0.93, 4, "The witnessed factory acceptance test is excluded from this proposal."),
                (names[6], 1.06, None, "Seismic certification is priced as an alternate, subject to final anchorage "
                                       "details.")]
        paths = []
        for k, (bidder, f, skip, note) in enumerate(plan):
            f_ = d / f"bid_{'abc'[k]}.xlsx"
            paths.append(f"demo/scenario/bids/{f_.name}")
            if f_.is_file():  # committed files are reused so document hashes (and the replay cache) stay stable
                continue
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Letter"
            ws.append(["Bid letter", f"Bidder: {bidder}"])
            ws.append(["Package", "Low-voltage switchgear"])
            ws.append(["Paragraph 1", f"{bidder} submits this proposal for the low-voltage switchgear package. "
                                      f"{note} This proposal is valid for 60 days from the bid date."])
            ws.append([None, None])
            ws.append([FOOTER, None])
            ps = wb.create_sheet("Price Schedule")
            ps.append(["Item", "Description", "Qty", "Unit", "Unit Price", "Extended"])
            tot = 0.0
            for i, (desc, q, u, price) in enumerate(scope):
                if skip == i:
                    continue
                up = round(price * f, 2)
                tot += round(up * q, 2)
                ps.append([str(i + 1), desc, q, u, up, round(up * q, 2)])
            ps.append([None, "Total Bid Price", None, None, None, round(tot, 2)])
            ps.append([None, None, None, None, None, None])
            ps.append([FOOTER, None, None, None, None, None])
            wb.properties.created = wb.properties.modified = datetime(2027, 1, 4)  # same bytes on every run
            wb.save(f_)
        return paths

    def s15(s: Step) -> None:
        items = [{"item_key": _key(d), "description": d, "qty": float(q), "tag": f"LV-{i + 1}"}
                 for i, (d, q, _u, _p) in enumerate(scope)]
        _run(s, {"package": {"name": "Low-voltage switchgear", "scope_items": items},
                 "bids": [{"path": b} for b in write_bids()]})

    def s21(s: Step) -> None:
        if not ctx.get("reqs"):
            s.skipped = "step 1 produced no numeric requirements to check"
            return
        _run(s, {"requirements": ctx["reqs"], "submittal_docs": [{"path": UPS_SHEET}]})

    def s5(s: Step) -> None:
        ests = []
        for desc, _m, rv, ru, qty, _t in ITEMS:
            sub = Step(s.num, s.specialist, s.title, s.note)
            res = _run(sub, {"item": {"item_key": _key(desc), "description": desc, "rating_value": rv,
                                      "rating_unit": ru, "qty": qty}, "region": "US", "order_date": ORDER_DATE})
            if sub.env:
                sub.env["result"] = dict(sub.env.get("result") or {}, item=desc)
            ests.append((desc, sub.env))
            if res and res.get("p50_weeks") is not None:
                ctx.setdefault("lt", {})[_key(desc)] = res
        s.env = {"multi": [{"item": d, "envelope": e} for d, e in ests]}
        s.request = {"items": [d for d, *_ in ITEMS]}
        s.env = _merge_envelopes([e for _, e in ests], s.specialist)

    def pos() -> list[dict]:
        out = []
        slack = [12, 21, 28]
        for i, (desc, _m, _rv, _ru, qty, _t) in enumerate(ITEMS):
            lt = ctx.get("lt", {}).get(_key(desc), {})
            weeks = lt.get("p50_weeks") or 30
            promised = date.fromisoformat(ORDER_DATE) + timedelta(weeks=weeks)
            out.append({"po_number": f"PO-{7200 + i}", "vendor": {"name": names[1 + i], "country": "US"},
                        "lines": [{"line": "1", "item_key": _key(desc), "description": desc, "qty": qty,
                                   "unit_price": [1_450_000.0, 410_000.0, 620_000.0][i],
                                   "promised_date": promised.isoformat(),
                                   "need_date": (promised + timedelta(days=slack[i])).isoformat()}]})
        return out

    def msgs(po_list: list[dict]) -> list[dict]:
        def addr(i: int) -> str:
            return people[i].lower().replace(" ", ".") + "@" + names[1 + i].lower().split()[0] + ".example"

        gen, ups = po_list[0], po_list[1]
        new_gen = date.fromisoformat(gen["lines"][0]["promised_date"]) + timedelta(days=35)
        return [
            {"message_id": "demo-msg-001", "received_at": "2027-03-02T15:09:00Z", "from_addr": addr(0),
             "subject": f"RE: {gen['po_number']} delivery update",
             "body": f"Hello,\n\nWe have to revise the ship date for PO {gen['po_number']} line 1 "
                     f"({gen['lines'][0]['description']}) because of an engine supplier delay. The new promised "
                     f"delivery date is {new_gen.isoformat()}.\n\nRegards,\n{people[0]}\n\n-- \n{FOOTER}"},
            {"message_id": "demo-msg-002", "received_at": "2027-03-03T10:30:00Z", "from_addr": addr(1),
             "subject": f"RE: {ups['po_number']} status",
             "body": f"Hi,\n\nConfirming PO {ups['po_number']} line 1 ({ups['lines'][0]['description']}) is on "
                     f"schedule for {ups['lines'][0]['promised_date']}.\n\n{people[1]}\n\n-- \n{FOOTER}"},
        ]

    def s25(s: Step) -> None:
        p = pos()
        ctx["pos"] = p
        ctx["exp"] = _run(s, {"state_id": "demo-chain-electrical", "pos": p, "messages": msgs(p)})

    def schedule_csv() -> Path:
        gen = ctx.get("lt", {}).get(_key(ITEMS[0][0]), {}).get("p50_weeks") or 30
        shell = int(gen * 7) + 11  # building and pads are ready 12 days after an on-time generator arrives
        rows = ["activity_id,name,duration_days,predecessors,item_key", "A001,Notice to proceed,1,,",
                f"A002,Building shell and equipment pads,{shell},A001,"]
        ids = []
        for i, (desc, _m, _rv, _ru, _q, tag) in enumerate(ITEMS):
            b = 10 + i * 10
            rows += [f"A{b}0,Prepare submittal {tag},10,A001,", f"A{b}1,Review and approve submittal {tag},14,A{b}0,",
                     f"A{b}2,Set {tag},5,A{b + 0}1;A002,{_key(desc)}",
                     f"A{b}3,Connect and test {tag},12,A{b}2,"]
            ids.append(f"A{b}3")
        rows += [f"A900,Integrated systems test,10,{';'.join(ids)},", "A910,Data hall energized,0,A900,"]
        text = "\n".join(rows) + "\n"
        p = SCEN / "schedule.csv"
        p.write_text(text)
        return p

    def s24(s: Step) -> None:
        schedule_csv()
        req = {"schedule": {"path": "demo/scenario/schedule.csv"}, "project_start": ORDER_DATE,
               "milestones": ["A910"], "pos": ctx.get("pos", pos())}
        if ctx.get("exp"):
            req["updates"] = [ctx["exp"]]
        lts = [{"item_key": k, "p10_weeks": v["p10_weeks"], "p50_weeks": v["p50_weeks"],
                "p90_weeks": v["p90_weeks"], "as_of": v.get("as_of") or ORDER_DATE}
               for k, v in ctx.get("lt", {}).items() if None not in (v.get("p10_weeks"), v.get("p90_weeks"))]
        if lts:
            req["lead_times"] = lts
        _run(s, req)

    def s29(s: Step) -> None:
        _run(s, {"po_line": {"original_price": 250000.0, "currency": "USD", "base_date": "2024-03-15"},
                 "claim": {"requested_pct": 6.0, "claim_date": "2026-07-02", "cited_index": "WPU1174"},
                 "clause_doc": {"path": "demo/scenario/escalation_clause.pdf"}})

    add("1", "spec_requirements_extractor", "Extract UPS requirements from the spec (UFGS 26 33 53)",
        "Reads the spec section and returns cited requirements.", s1)
    add("6", "vendor_discovery", "Find low-voltage switchgear vendors on the web", "Web search and fetch; cited quotes.", s6)
    add("7a", "vendor_prequalification", "Pre-qualify a fictional vendor (ends needs_review on purpose)",
        "A made-up vendor has no public record, so the checks cannot pass and a person is asked.", s7a)
    add("7b", "vendor_prequalification", "Pre-qualify the top discovered vendor (list screens)",
        "Sanctions and debarment lists are screened by Python.", s7b)
    add("15", "bid_leveling", "Level three synthetic switchgear bids",
        "Bids are synthetic spreadsheets with one exclusion and one alternate; totals are computed in Python.", s15)
    add("21", "submittal_compliance", "Check the UPS data sheet against the extracted requirements",
        "Requirements from step 1 against the Galaxy VX technical specification.", s21)
    add("5", "lead_time_predictor", "Predict lead times for the generator, UPS and switchgear",
        "Percentile range from the lead-time reference table (computed in Python).", s5)
    add("25", "expediting_tracker", "Process supplier emails against three synthetic POs",
        "PO promised dates come from step 5 (P50); one supplier announces a slip.", s25)
    add("24", "schedule_delivery_risk", "Which late deliveries threaten the energization milestone",
        "Critical-path math in Python, fed by steps 5 and 25.", s24)
    add("29", "price_escalation_analyzer", "Assess a 6 percent price escalation claim",
        "Clause terms read from the PDF, index values from the BLS table, arithmetic in Python.", s29)
    return steps


def _merge_envelopes(envs: list[dict | None], specialist: str) -> dict:
    """Combine several runs of one specialist into one card: worst status, lowest confidence, all citations."""
    envs = [e for e in envs if e]
    rank = {"ok": 0, "not_found": 1, "needs_review": 2, "failed": 3}
    status = max((e["status"] for e in envs), key=lambda s: rank[s]) if envs else "failed"
    ev: list[dict] = []
    findings: list[dict] = []
    for i, e in enumerate(envs):
        for x in e.get("evidence", []):
            ev.append(dict(x, id=f"{x['id']}.{i + 1}"))
        for f in e.get("findings", []):
            findings.append(dict(f, id=f"{f['id']}.{i + 1}", evidence_ids=[f"{k}.{i + 1}" for k in f["evidence_ids"]]))
    return {"specialist": specialist, "status": status, "confidence": min([e["confidence"] for e in envs] or [0]),
            "result": {"runs": [e.get("result") for e in envs]}, "findings": findings, "evidence": ev,
            "handoff": {"needed": any(e["handoff"]["needed"] for e in envs), "reason": None,
                        "question_for_human": None}, "warnings": [w for e in envs for w in e.get("warnings", [])],
            "usage": {"llm_calls": sum(e["usage"]["llm_calls"] for e in envs), "cache_hit": all(
                e["usage"].get("cache_hit") for e in envs)}}


# --------------------------------------------------------------------------- report

def _summary(step: Step) -> list[str]:
    e = step.env or {}
    r = e.get("result") or {}
    out: list[str] = []
    sp = step.specialist
    if sp == "spec_requirements_extractor":
        out.append(f"{len(r.get('requirements', []))} requirements from section {r.get('section_number')} "
                   f"({r.get('section_title')})")
        out += [f"{q['section_ref']}: {q['parameter']} ({q.get('comparator')}) {q.get('value')} {q.get('unit') or ''}"
                for q in r.get("requirements", []) if q.get("parameter") and q.get("comparator") != "text"][:6]
    elif sp == "vendor_discovery":
        out += [f"{v['name']}: {v['relevance_reason']}" for v in r.get("vendors", [])[:5]] or ["no vendors found"]
    elif sp == "vendor_prequalification":
        out.append(f"overall: {r.get('overall')}")
        out += [f"{x['check']}: {x['outcome']}, {x['detail']}" for x in r.get("scorecard", [])]
    elif sp == "bid_leveling":
        out += [f"{t['bidder']}: leveled total {t.get('total')}" for t in r.get("leveled_totals", r.get("totals", []))]
        rec = r.get("recommendation") or {}
        out.append(f"recommendation: {rec.get('bidder')}; " + "; ".join(rec.get("reasons", [])[:2]))
    elif sp == "submittal_compliance":
        out.append(f"counts: {r.get('counts')}")
        out += [f"{i['req_id']} {i['status']}: {i.get('parameter')} spec {i.get('spec_value')} vs submitted "
                f"{i.get('submitted_value')}" for i in r.get("items", [])[:6]]
    elif sp == "lead_time_predictor":
        for run in r.get("runs", []):
            if run and run.get("p50_weeks") is None:
                out.append(f"{run.get('item')}: no estimate (no reference data for this category)")
            elif run:
                out.append(f"{run.get('item')} [{run.get('category')}]: P10 {run.get('p10_weeks')}, P50 {run.get('p50_weeks')}, "
                           f"P90 {run.get('p90_weeks')} weeks ({run.get('data_points_used')} reference rows)")
    elif sp == "expediting_tracker":
        out.append(f"{len(r.get('updates', []))} updates, {len(r.get('slips', []))} slips, "
                   f"{len(r.get('chase_emails', []))} chase emails")
        out += [f"slip: {x['po_number']} line {x['line']} moved {x['slip_days']} days" for x in r.get("slips", [])]
    elif sp == "schedule_delivery_risk":
        out += [f"rank {a['rank']}: {a['item_key']} late {a['delay_days']} days, critical={a['critical']}, "
                f"milestone impact {a['milestone_impact_days']} days" for a in r.get("at_risk", [])]
        out += [f"milestone {m['activity_id']}: {m['impact_days']} days" for m in r.get("milestone_impacts", [])]
    elif sp == "price_escalation_analyzer":
        out.append(f"verdict: {r.get('verdict')}; justified {r.get('justified_pct')} percent "
                   f"({r.get('justified_amount')}), requested {r.get('requested_amount')}")
    return out or [json.dumps(r)[:300]]


def _link(ev: dict) -> tuple[str, str]:
    """(label, href) for one evidence item; files link relative to demo/out/report.html."""
    loc = ev.get("locator", {})
    title = ev.get("source_title", "")
    if loc.get("url") or title.startswith("http"):
        u = loc.get("url") or title
        return u, u
    cands = [ROOT / title, ROOT / SPEC_SECTION, ROOT / UPS_SHEET, SCEN / "escalation_clause.pdf", SCEN / "schedule.csv"]
    base = Path(title).name
    path = next((c for c in cands if c.name == base and c.is_file()), None)
    if path is None:
        for pat in (ROOT / "data").rglob(base) if base else []:
            path = pat
            break
    where = ", ".join(f"{k} {v}" for k, v in loc.items() if k in ("page", "sheet", "row", "section") and v)
    label = f"{base}" + (f" ({where})" if where else "")
    if path is None:
        return label, ""
    href = os.path.relpath(path, OUT).replace(" ", "%20")
    if loc.get("page") and path.suffix == ".pdf":
        href += f"#page={loc['page']}"
    return label, href


CSS = ("body{font:15px/1.5 system-ui,sans-serif;max-width:900px;margin:2em auto;padding:0 1em;color:#1a1a1a}"
       ".card{border:1px solid #ccc;border-radius:8px;padding:1em 1.2em;margin:1em 0}"
       ".ok{border-left:6px solid #2a7d3f}.needs_review{border-left:6px solid #b7791f}"
       ".not_found{border-left:6px solid #888}.failed{border-left:6px solid #b3261e}.skipped{border-left:6px solid #888;"
       "background:#f6f6f6}h2{margin:0 0 .3em;font-size:1.1em}.meta{color:#555;font-size:.9em}"
       "blockquote{margin:.3em 0;padding-left:.8em;border-left:3px solid #ddd;color:#333;font-size:.9em}"
       "li{margin:.15em 0}.pill{display:inline-block;padding:0 .6em;border-radius:1em;background:#eee;font-size:.85em}")


def _card(s: Step) -> str:
    h = html.escape
    if s.skipped or not s.env:
        return (f'<div class="card skipped"><h2>#{h(s.num)} {h(s.title)}</h2><p class="meta">{h(s.specialist)}</p>'
                f'<p><span class="pill">skipped</span> {h(s.skipped or "no result")}</p></div>')
    e = s.env
    parts = [f'<div class="card {e["status"]}"><h2>#{h(s.num)} {h(s.title)}</h2>',
             f'<p class="meta">{h(s.specialist)}. {h(s.note)}</p>',
             f'<p><span class="pill">status: {h(e["status"])}</span> <span class="pill">confidence: '
             f'{e["confidence"]:.2f}</span> <span class="pill">LLM calls: {e["usage"]["llm_calls"]}</span></p>',
             "<ul>" + "".join(f"<li>{h(x)}</li>" for x in _summary(s)) + "</ul>"]
    ho = e.get("handoff") or {}
    if ho.get("needed"):
        parts.append(f"<p><b>Needs a person:</b> {h(ho.get('reason') or '')} <i>{h(ho.get('question_for_human') or '')}"
                     "</i></p>")
    if e.get("warnings"):
        parts.append("<p class='meta'>Warnings: " + h("; ".join(e["warnings"][:4])) + "</p>")
    ev = e.get("evidence", [])
    if ev:
        parts.append(f"<details><summary>{len(ev)} citations</summary><ol>")
        for x in ev[:25]:
            label, href = _link(x)
            a = f'<a href="{h(href)}">{h(label)}</a>' if href else h(label)
            ok = "verified" if x.get("verified") else "unverified"
            parts.append(f"<li>{a} <span class='meta'>[{x['id']}, {ok}]</span><blockquote>{h(x['quote'][:300])}"
                         "</blockquote></li>")
        parts.append("</ol></details>")
    parts.append("</div>")
    return "".join(parts)


def _write(steps: list[Step], replay: bool) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    mode = "replayed from demo/cache (offline)" if replay else "live run (cloud profile)"
    body = "".join(_card(s) for s in steps)
    (OUT / "report.html").write_text(
        f"<!doctype html><html><head><meta charset='utf-8'><title>Kaya demo chain</title><style>{CSS}</style></head>"
        f"<body><h1>Data-center electrical package: 2 MW generator, UPS, LV switchgear</h1>"
        f"<p class='meta'>{html.escape(mode)}. Dev documents and synthetic POs and emails only. "
        f"{html.escape(FOOTER)}.</p>{body}</body></html>")
    lines = [f"Kaya demo chain, {mode}", ""]
    for s in steps:
        lines.append(f"== #{s.num} {s.specialist}: {s.title}")
        if s.skipped or not s.env:
            lines += [f"   skipped: {s.skipped}", ""]
            continue
        lines.append(f"   status={s.env['status']} confidence={s.env['confidence']:.2f}")
        lines += [f"   - {x}" for x in _summary(s)]
        ho = s.env.get("handoff") or {}
        if ho.get("needed"):
            lines.append(f"   needs a person: {ho.get('reason')} / {ho.get('question_for_human')}")
        lines.append(f"   citations: {len(s.env.get('evidence', []))}")
        lines.append("")
    (OUT / "transcript.txt").write_text("\n".join(lines))


def _track_hits() -> set[Path]:
    """Record every cache file read during a replay (used by --prune to keep only the entries the chain uses)."""
    from kaya.engine import cache

    hits: set[Path] = set()
    orig = cache.get

    def get(key: str, namespace: str = "llm") -> dict | None:
        val = orig(key, namespace)
        if val is not None:
            hits.add(cache.path_for(key, namespace))
        return val

    cache.get = get  # type: ignore[assignment]
    return hits


def _prune(hits: set[Path]) -> None:
    """Replace demo/cache by the files a replay actually read."""
    tmp = Path(os.environ["KAYA_CACHE_DIR"])
    keep = [(h.relative_to(tmp), h) for h in hits if tmp in h.parents]
    shutil.rmtree(CACHE)
    for rel, src in keep:
        (CACHE / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, CACHE / rel)
    print(f"demo/cache pruned to {len(keep)} entries")


def main(replay: bool = False, prune: bool = False) -> int:
    """Run the chain and write demo/out/report.html and transcript.txt. Returns 0 when the report was written."""
    sys.path.insert(0, str(ROOT))
    runs = _setup(replay)
    hits = _track_hits() if prune and replay else None
    try:
        steps = _chain()
        _write(steps, replay)
        if hits is not None and all(s.env or s.skipped for s in steps):
            _prune(hits)
    finally:
        shutil.rmtree(runs, ignore_errors=True)
    done = [s for s in steps if s.env]
    print(f"demo: {len(done)}/{len(steps)} steps ran; report at {OUT / 'report.html'}")
    return 0 if done else 1


if __name__ == "__main__":
    raise SystemExit(main(replay="--replay" in sys.argv, prune="--prune" in sys.argv))
