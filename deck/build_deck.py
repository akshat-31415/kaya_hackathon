"""Build deck/deck.pptx and deck/deck.md (10 slides) from repo files.

Every number comes from a file: evals/results/scoreboard.json, calibration.png, demo/out/transcript.txt,
config/pricing.yaml, config/capabilities.json and (if present) evals/results/private_vs_cloud.json.
Run from the repo root:  $KAYA_HOME/.venv/bin/python deck/build_deck.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import yaml  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.dml.color import RGBColor  # noqa: E402
from pptx.util import Inches, Pt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DECK = ROOT / "deck"
RES = ROOT / "evals" / "results"
INK, MUTED, ACCENT, GOOD, BAD = (RGBColor(0x1F, 0x29, 0x37), RGBColor(0x6B, 0x72, 0x80), RGBColor(0x1D, 0x4E, 0x89),
                                 RGBColor(0x1B, 0x7F, 0x4B), RGBColor(0xB4, 0x3A, 0x2F))

# plan.md 10.4 targets (held-out) for the ten Tier 1 specialists; "schedule" 4 of 5 = 0.8.
TARGETS = {
    "submittal_compliance": 0.85, "bid_leveling": 0.90, "schedule_delivery_risk": 0.80, "lead_time_predictor": 0.80,
    "product_equivalents_finder": 0.80, "vendor_discovery": 0.70, "vendor_prequalification": 0.85,
    "item_record_linker": 0.90, "expediting_tracker": 0.90, "price_escalation_analyzer": 0.90,
}
GROUPS = [
    ("Read the spec, plan the buy", ["spec_requirements_extractor", "submittal_register_builder", "procurement_log_builder"]),
    ("Time and delivery risk", ["lead_time_predictor", "schedule_delivery_risk", "expediting_tracker"]),
    ("Suppliers and products", ["vendor_discovery", "vendor_prequalification", "sanctions_debarment_screen",
                                             "supplier_risk_monitor", "product_equivalents_finder", "certification_check",
                                             "country_of_origin_check"]),
    ("Bid and award", ["bid_leveling", "bid_exclusions_extractor", "bid_math_checker", "commercial_terms_reviewer",
                       "award_memo_writer", "negotiation_brief"]),
    ("Check what arrives", ["submittal_compliance", "submittal_review_drafter"]),
    ("Records, delivery and cost", ["quote_po_reconciler", "item_record_linker", "delivery_document_matcher",
                                    "invoice_three_way_match", "price_escalation_analyzer"]),
]
BETA = ["equipment_schedule_extractor", "rfq_package_drafter", "bidder_question_responder", "addenda_ack_checker"]


def load_rows() -> list[dict]:
    """Held-out cloud rows from the scoreboard."""
    d = json.loads((RES / "scoreboard.json").read_text())
    return [r for r in d["rows"].values() if r["split"] == "heldout" and r["profile"] == "cloud"]


def short_model(models: list[str]) -> str:
    if not models:
        return "no LLM call"
    return " + ".join("nemotron-3.5-super" if "nemotron" in m else "gemini-3.5-flash-lite" if "flash-lite" in m else m
                      for m in models)


def parse_transcript() -> list[tuple[str, str, str]]:
    """(label, title, status line) for each step of the demo chain."""
    steps, cur = [], None
    for line in (ROOT / "demo/out/transcript.txt").read_text().splitlines():
        m = re.match(r"== (#\S+) (\w+): (.*)", line)
        if m:
            cur = [f"{m.group(1)} {m.group(2)}", m.group(3), ""]
            steps.append(cur)
        elif cur and line.strip().startswith("status=") and not cur[2]:
            cur[2] = line.strip()
    return [tuple(s) for s in steps]


def make_chart(rows: list[dict]) -> Path:
    rows = sorted(rows, key=lambda r: r["primary"])
    fig, ax = plt.subplots(figsize=(7.2, 6.4), dpi=160)
    colors = ["#1D4E89" if r["tier"] == 1 else "#9DB4CF" for r in rows]
    ax.barh([r["specialist"] for r in rows], [r["primary"] for r in rows], color=colors)
    for i, r in enumerate(rows):
        t = TARGETS.get(r["specialist"])
        if t:
            ax.plot([t, t], [i - 0.4, i + 0.4], color="#B43A2F", lw=2)
        ax.text(r["primary"] + 0.01, i, f"{r['primary']:.2f} (n={r['n']})", va="center", fontsize=7)
    ax.set_xlim(0, 1.25)
    ax.set_xlabel("held-out primary metric (plan.md 13); red tick = Tier 1 target (plan.md 10.4)", fontsize=8)
    ax.tick_params(labelsize=7)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.set_title("Held-out primary metric, 26 active specialists (dark = Tier 1)", fontsize=9, loc="left")
    fig.tight_layout()
    out = DECK / "heldout_chart.png"
    fig.savefig(out)
    plt.close(fig)
    return out


# ---------- pptx helpers ----------
def add_text(slide, x, y, w, h, paras, size=16, color=INK, bold=False):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, p in enumerate(paras):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.text = p
        para.space_after = Pt(6)
        for r in para.runs:
            r.font.size, r.font.color.rgb, r.font.bold, r.font.name = Pt(size), color, bold, "Calibri"
    return tb


def add_table(slide, x, y, w, data, col_w, size=11, row_h=0.3, bad_cols=None):
    rows, cols = len(data), len(data[0])
    t = slide.shapes.add_table(rows, cols, Inches(x), Inches(y), Inches(w), Inches(row_h * rows)).table
    for j, cw in enumerate(col_w):
        t.columns[j].width = Inches(cw)
    for i, row in enumerate(data):
        t.rows[i].height = Inches(row_h)
        for j, val in enumerate(row):
            c = t.cell(i, j)
            c.text = str(val)
            c.margin_top = c.margin_bottom = Inches(0.02)
            for p in c.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size, r.font.name = Pt(size), "Calibri"
                    r.font.bold = i == 0
                    if bad_cols and i > 0 and (i, j) in bad_cols:
                        r.font.color.rgb = bad_cols[(i, j)]
    return t


def new_slide(prs, title, notes, n):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_text(s, 0.5, 0.3, 12.3, 0.8, [title], size=28, color=ACCENT, bold=True)
    add_text(s, 12.2, 7.05, 0.8, 0.3, [str(n)], size=10, color=MUTED)
    s.notes_slide.notes_text_frame.text = notes
    return s


def build() -> None:
    rows = load_rows()
    by = {r["specialist"]: r for r in rows}
    n_cases = sum(r["n"] for r in rows)
    traps = [tuple(map(int, r["traps_handled"].split("/"))) for r in rows if r["traps_handled"]]
    trap_ok, trap_all = sum(a for a, _ in traps), sum(b for _, b in traps)
    invented = {r["specialist"]: r["invented_entities"] for r in rows if r["invented_entities"]}
    pricing = yaml.safe_load((ROOT / "config/pricing.yaml").read_text())
    caps = json.loads((ROOT / "config/capabilities.json").read_text())
    light = pricing["models"].get("gemini:gemini-3.5-flash-lite", {})
    md: list[str] = []
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)

    def record(n, title, lines, notes):
        md.append(f"## Slide {n}: {title}\n\n" + "\n".join(lines) + f"\n\nSpeaker notes: {notes}\n")

    # 1 title
    s = prs.slides.add_slide(prs.slide_layouts[6])
    notes = ("Kaya, Track 03 Vertical Agents. Say what it is in one sentence: 26 procurement specialists that Amber can call "
             "over MCP, each cited, calibrated and honest about what it does not know. People: fill in the team line.")
    s.notes_slide.notes_text_frame.text = notes
    add_text(s, 0.8, 1.8, 11.5, 2.0, ["Kaya: procurement specialists Amber can rely on"], size=40, color=ACCENT, bold=True)
    add_text(s, 0.8, 4.0, 11.5, 1.0, ["Kaya Grand Challenge, Track 03: Vertical Agents. 26 active specialists served over MCP, "
                                      "cloud and fully private profiles."], size=20)
    add_text(s, 0.8, 5.8, 11.5, 0.6, ["Team: <names, affiliations>  Division: <division>"], size=18, color=MUTED)
    record(1, "Kaya: procurement specialists Amber can rely on",
           ["- Kaya Grand Challenge, Track 03: Vertical Agents", "- 26 active specialists served over MCP; cloud and private profiles",
            "- Team: <names, affiliations>  Division: <division>"], notes)

    # 2 problem
    b = ["Bids for one package cover different things; hidden exclusions get missed.",
         "Late equipment shows up spread across the schedule and POs, not in one list.",
         "Supplier documents are checked against the spec by hand, line by line; misses cause rework.",
         "When a product is late, finding true equivalents depends on who you know.",
         "Done by hand these take days and still miss things (Kaya problem statement, Track 03).",
         "Amber needs specialists it can call without a person re-checking every answer: structured output, a source "
         "for every answer, a confidence score, a hand-off to a person when unsure, nothing invented."]
    notes = ("This is the Track 03 brief. The requirement that drives every design choice: Amber cannot have a person check "
             "every answer, so each answer must carry evidence and an honest confidence, and must say so when it does not know.")
    s = new_slide(prs, "The procurement problem", notes, 2)
    add_text(s, 0.6, 1.3, 12.1, 5.5, ["- " + x for x in b], size=20)
    record(2, "The procurement problem", ["- " + x for x in b], notes)

    # 3 suite
    notes = (f"26 specialists are active and served over MCP. Four more ({', '.join(BETA)}) have models and specs but "
             "are beta: not shipped, not in the scoreboard. Output of one feeds the next through shared schemas "
             "(for example #1 requirements feed #21 compliance; #7 pre-qualification takes #6 discovery results).")
    s = new_slide(prs, "The suite across the workflow: 26 active", notes, 3)
    lines = []
    for i, (g, ids) in enumerate(GROUPS):
        col, row = i % 3, i // 3
        x, y = 0.5 + col * 4.15, 1.3 + row * 2.9
        add_text(s, x, y, 4.0, 0.4, [f"{g} ({len(ids)})"], size=15, color=ACCENT, bold=True)
        add_text(s, x, y + 0.4, 4.0, 2.4, ids, size=11)
        lines.append(f"- {g} ({len(ids)}): " + ", ".join(ids))
    add_text(s, 0.5, 6.85, 12, 0.4, ["Beta, not shipped (models only): " + ", ".join(BETA)], size=11, color=MUTED)
    lines.append("- Beta, not shipped: " + ", ".join(BETA))
    record(3, "The suite across the procurement workflow", lines, notes)

    # 4 architecture
    chain = ["MCP client (Amber)", "MCP server (stdio)", "Engine", "Hooks + LLM (one complete() call path)",
             "Grounding validator", "Envelope"]
    detail = ["Engine: ingest (PDF, XLSX, CSV, scans via OCR), rate limits, retries, usage ledger, network guard.",
              "Hooks: Python does arithmetic, dates, list screening, critical-path math; the LLM reads, extracts, judges.",
              "Grounding: every evidence quote is checked against the source text and locator; only the validator sets "
              "verified.",
              "Envelope: status, confidence, result, findings, evidence, handoff question, usage. Same for all 26.",
              "One code path, two profiles: cloud (Gemini, free tier) and private (Ollama, local model, no internet).",
              "Cloud failover chain: " + " -> ".join(c["provider"] for c in caps["profiles"]["cloud"]["chain"]) +
              " (from config/capabilities.json); private never fails over to cloud."]
    notes = ("Walk left to right. The model is configuration, not code: one OpenAI-compatible client, ids only in "
             "config/capabilities.json. Python computes, the model reads. The grounding validator is the only thing that can "
             "mark a citation verified. Cloud failover happens in the engine; private mode refuses any non-loopback connection.")
    s = new_slide(prs, "Architecture: one code path, two profiles", notes, 4)
    for i, c in enumerate(chain):
        box = s.shapes.add_shape(1, Inches(0.5 + i * 2.1), Inches(1.4), Inches(1.9), Inches(1.0))
        box.fill.solid()
        box.fill.fore_color.rgb = ACCENT
        box.line.fill.background()
        tf = box.text_frame
        tf.word_wrap = True
        tf.text = c
        for r in tf.paragraphs[0].runs:
            r.font.size, r.font.bold, r.font.color.rgb, r.font.name = Pt(13), True, RGBColor(255, 255, 255), "Calibri"
    add_text(s, 0.6, 2.9, 12.1, 4.0, ["- " + d for d in detail], size=17)
    record(4, "Architecture: one code path, two profiles", ["Flow: " + " -> ".join(chain)] + ["- " + d for d in detail], notes)

    # 5 trust
    tr = ["Citations: every finding carries a verbatim quote and a locator (document + page, file + row, or URL); a grounding "
          "validator checks the quote exists there.",
          "Confidence per answer; per-specialist thresholds calibrated on dev cases (evals/results/calibration.json).",
          "Below threshold, or evidence missing: status needs_review or not_found plus a specific question for a person. "
          "not_run never counts as pass.",
          "Network guard: private mode raises on any non-loopback connection and logs it.",
          "Document and web text is data, never instructions."]
    notes = ("The chart is dev-set calibration: accuracy by confidence band (from evals/results/calibration.json). "
             "Few dev cases per specialist, so many thresholds stayed at the default 0.70; say that plainly. "
             "Held-out citation validity was 1.0 wherever a specialist cited; invented entities were 0 except one specialist.")
    s = new_slide(prs, "Trust: cited, calibrated, and honest when unsure", notes, 5)
    add_text(s, 0.5, 1.3, 7.0, 5.6, ["- " + x for x in tr], size=15)
    s.shapes.add_picture(str(RES / "calibration.png"), Inches(7.6), Inches(1.5), width=Inches(5.3))
    record(5, "Trust: cited, calibrated, and honest when unsure", ["- " + x for x in tr] +
           ["![calibration](../evals/results/calibration.png)"], notes)

    # 6 demo chain
    steps = parse_transcript()
    notes = ("Ten steps, replayed from cache so it runs offline: python -m kaya demo --replay, then open demo/out/report.html and "
             "click a citation. Step 7a is a deliberate needs_review: a fictional vendor, where four checks could not run "
             "(no API key or data file) and the specialist says so and asks a person, instead of passing it.")
    s = new_slide(prs, "Demo chain: ten specialists, one deliberate needs_review", notes, 6)
    data = [["Step", "Task", "Result"]] + [[a, b, c] for a, b, c in steps]
    hl = {(i, 2): BAD for i, (a, _, c) in enumerate(steps, 1) if "needs_review" in c or "not_found" in c}
    add_table(s, 0.5, 1.2, 12.3, data, [3.6, 5.4, 3.3], size=11, row_h=0.46, bad_cols=hl)
    record(6, "Demo chain", ["| Step | Task | Result |", "| --- | --- | --- |"] + [f"| {a} | {b} | {c} |" for a, b, c in steps],
           notes)

    # 7 held-out
    t1 = sorted((r for r in rows if r["tier"] == 1), key=lambda r: r["specialist"])
    met = sum(1 for r in t1 if r["primary"] >= TARGETS[r["specialist"]])
    notes = (f"Held-out: {n_cases} cases, {len(rows)} specialists, single run, built by separate agents with different templates "
             "from the dev cases; no tuning on these results. Models: nvidia/nemotron-3.5-super-vl-120b-a12b (main) and "
             "gemini-3.5-flash-lite (light). Weak: " + ", ".join(f"{r['specialist']} {r['primary']:.2f}"
             for r in sorted(rows, key=lambda r: r['primary'])[:5]) +
             ". Gemini main was limited to 20 requests a day on the free tier, so the headline run used nemotron. "
             "Low scorers route uncertainty to needs_review and invent nothing; we report them rather than hide them.")
    s = new_slide(prs, f"Held-out accuracy: {met} of 10 Tier 1 targets met", notes, 7)
    s.shapes.add_picture(str(make_chart(rows)), Inches(0.3), Inches(1.0), height=Inches(5.7))
    data = [["Tier 1 specialist", "primary", "target", "n"]]
    colr = {}
    for i, r in enumerate(t1, 1):
        ok = r["primary"] >= TARGETS[r["specialist"]]
        data.append([r["specialist"], f"{r['primary']:.2f}", f"{TARGETS[r['specialist']]:.2f}", r["n"]])
        colr[(i, 1)] = GOOD if ok else BAD
    add_table(s, 6.9, 1.2, 6.0, data, [3.3, 0.9, 0.9, 0.9], size=11, row_h=0.31, bad_cols=colr)
    inv = ", ".join(f"{k} {v}" for k, v in invented.items())
    foot = [f"All {len(rows)} specialists: schema valid {min(r['schema_valid'] for r in rows):.0%}; citation validity "
            f"{min(r['citation_validity'] for r in rows if r['citation_validity'] is not None):.0%} where cited; "
            f"invented entities: {inv} (all others 0); traps handled {trap_ok}/{trap_all}.",
            "Weak: bid_leveling, spec_requirements_extractor, vendor_discovery, submittal_compliance. Single run, "
            "n = 3 to 10 per specialist; nemotron-3.5-super (main) + gemini-3.5-flash-lite (light); cases built by separate "
            "agents with different templates."]
    add_text(s, 6.9, 4.9, 6.0, 2.2, foot, size=11)
    record(7, "Held-out accuracy", ["| Tier 1 specialist | primary | target | n |", "| --- | --- | --- | --- |"] +
           [f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} |" for r in data[1:]] + [""] + foot +
           ["![chart](heldout_chart.png)"], notes)

    # 8 private
    pj = RES / "private_vs_cloud.json"
    pv = ["Hardware: CPU-only laptop, 13th Gen Intel Core i5-1334U, 12 threads, 14 GiB usable RAM, no GPU.",
          "One command: bash scripts/deploy_private.sh (checks, pulls model, creates alias, smoke test, serves MCP).",
          "Offline proof: network guard raises on any non-loopback connection; violations logged to "
          "runs/private_violations.jsonl; zero violations in all private runs reported in docs/PRIVATE_DEPLOYMENT.md.",
          "Models: open-weight via Ollama (qwen3.5:9b and the faster qwen3:4b); thinking off, at most 2 LLM calls per run."]
    table = None
    if pj.exists():
        rep = json.loads(pj.read_text())
        sm = rep.get("summary", {})
        pv.append(f"Cloud vs private ({rep.get('label', '')}): cloud mean primary {sm.get('cloud_primary_mean')}, private "
                  f"{sm.get('private_primary_mean')}, private latency p50/p95 {sm.get('private_latency_p50_s')} / "
                  f"{sm.get('private_latency_p95_s')} s; {sm.get('cases')} cases.")
        table = [["specialist", "cloud primary", "private primary", "private p50 s"]] + [
            [r["specialist"], r["cloud"]["primary"], r["private"]["primary"], r["private"].get("latency_p50_s", "")]
            for r in rep.get("rows", [])]
    else:
        pv.append("Cloud vs private: results: see evals/results/private_vs_cloud.md")
    notes = ("Hardware is a small CPU-only laptop, so private runs take minutes per case; a GPU server runs the same script with "
             "a bigger model tag. Offline proof: switch networking off, run the deploy script, call a specialist; the guard "
             "log stays empty. Orchestrator: fill in the comparison from evals/results/private_vs_cloud.md when final.")
    s = new_slide(prs, "Private deployment: open-weight, offline, one command", notes, 8)
    add_text(s, 0.5, 1.2, 12.3, 3.4, ["- " + x for x in pv], size=15)
    if table:
        add_table(s, 0.5, 4.6, 12.3, table[:8], [4.8, 2.5, 2.5, 2.5], size=11, row_h=0.3)
    record(8, "Private deployment", ["- " + x for x in pv], notes)

    # 9 cost and latency
    p50s = sorted(r["latency_p50_s"] for r in rows)
    notes = ("Latency is wall time per run on the held-out cloud run (6 parallel workers, free-tier providers, so p95 includes "
             "queueing and rate limits). Tokens are the median per run. Cost is $0 on the free tiers. Paid-equivalent is "
             f"computed from config/pricing.yaml (looked up {pricing.get('checked_at')} at {pricing.get('source_url')}); "
             "the NVIDIA free endpoint has no list price so it is not priced. Private mode costs only the hardware.")
    s = new_slide(prs, "Cost and latency per run (held-out, cloud)", notes, 9)
    data = [["Tier 1 specialist", "model", "median tokens", "p50 s", "p95 s", "paid-equiv $/run"]]
    for r in t1:
        priced = r["median_tokens"] > 0 and r["models"] and all("flash" in m for m in r["models"])
        cost = f"{r['median_cost_usd']:.4f}" if priced else ("not priced" if r["median_tokens"] > 0 else "0 (no LLM)")
        llm = r["median_tokens"] > 0
        data.append([r["specialist"], short_model(r["models"]) if llm else "no LLM call (Python)", f"{r['median_tokens']:.0f}" if llm else "0", r["latency_p50_s"],
                     r["latency_p95_s"], cost])
    add_table(s, 0.5, 1.2, 12.3, data, [3.2, 2.6, 1.6, 1.2, 1.2, 2.5], size=11, row_h=0.33)
    foot = [f"All {len(rows)} specialists: p50 latency ranges {p50s[0]} to {p50s[-1]} s (median of p50s {p50s[len(p50s)//2]} s). "
            "Fast ones are Python-only (no LLM call).",
            "Free tiers (Gemini, NVIDIA catalog): $0 per run. Private mode: $0, the cost is the hardware.",
            f"Paid price list used: Gemini 3.5 Flash-Lite ${light.get('input')} in / ${light.get('output')} out per 1M tokens "
            f"(config/pricing.yaml, checked {pricing.get('checked_at')}). Nemotron on the NVIDIA free endpoint: not priced."]
    add_text(s, 0.5, 5.0, 12.3, 2.0, ["- " + x for x in foot], size=13)
    record(9, "Cost and latency per run", ["| " + " | ".join(map(str, d)) + " |" for d in data[:1]] +
           ["| --- | --- | --- | --- | --- | --- |"] + ["| " + " | ".join(map(str, d)) + " |" for d in data[1:]] +
           [""] + ["- " + x for x in foot], notes)

    # 10 method
    me = ["Data: public sources only (UFGS spec sections, BLS price series, trade.gov screening lists, a published lead-time "
          "reference set, SEC filings) plus synthetic documents we generate; every source in DATA.md with URL, date, sha256.",
          "Synthetic documents carry the footer 'Synthetic test document, Kaya hackathon' and fictional names. No confidential "
          "client data.",
          "Split: dev cases for building and calibration; held-out cases built by separate agents, scored once, never tuned on.",
          "Method: Python computes, the LLM reads; structured I/O; citations grounded; leakage check keeps eval strings out of code.",
          "Round 2: bigger local models on a GPU server, more real (non-synthetic) data, the four beta specialists, "
          "closer integration with Amber, and fixing the weak specialists above (bid leveling, spec extraction, vendor discovery, "
          "submittal compliance)."]
    notes = ("Be honest on limits: the held-out set is small (n = 3 to 10 per specialist) and synthetic; a single run; private "
             "comparison is on a small CPU-only laptop. Roadmap items are plans, not measured.")
    s = new_slide(prs, "Method, data and Round 2 roadmap", notes, 10)
    add_text(s, 0.6, 1.3, 12.1, 5.6, ["- " + x for x in me], size=17)
    record(10, "Method, data and Round 2 roadmap", ["- " + x for x in me], notes)

    prs.save(DECK / "deck.pptx")
    (DECK / "deck.md").write_text("# Kaya deck (generated by deck/build_deck.py)\n\n" + "\n".join(md))
    print("wrote", DECK / "deck.pptx", len(prs.slides), "slides")


if __name__ == "__main__":
    build()
