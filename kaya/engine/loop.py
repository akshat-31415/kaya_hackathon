"""The default LLM path for a specialist (plan.md section 8 item 4).

1. Build the prompt: base rules + prompt.md (system); the input JSON, Python-computed facts, pre-registered evidence
   and the input documents (within KAYA_MAX_INPUT_TOKENS) (user). Order: system -> documents -> task, so a second
   call reuses the cached prompt prefix.
2. Tool phase (if spec.tools is non-empty and max_turns > 0): `chat.completions.create` with tools; run each tool
   call (arguments validated by Pydantic); stop when the model makes no tool calls or max_turns is reached.
3. Final phase: one structured-output call that returns a `FinalAnswer` wrapper = the specialist's Result plus the
   evidence it cites (new ids M1, M2, ... with source_id, locator fields and a verbatim quote) and its findings.
4. The engine renumbers the model's evidence into the run's evidence list (E-ids) and rewrites every
   `*evidence_id(s)` field in the Result. Verification happens later, in grounding.py.
"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, Field, create_model

from kaya.engine import config, ingest
from kaya.engine.context import Final, RunContext
from kaya.engine.tools import Tool, resolve_tools, result_text
from kaya.schemas import DocumentRef


class EvidenceDraft(BaseModel):
    """A citation proposed by the model. The engine verifies it; the model never sets `verified`."""

    id: str = Field(description="New evidence id: M1, M2, ...")
    source_id: str = Field(description="source_id of the document or fetched page quoted")
    quote: str = Field(description="Verbatim text copied from the source (at most 300 characters)")
    page: int | None = Field(default=None, description="1-based PDF page of the quote")
    section: str | None = Field(default=None, description="Spec paragraph ref of the quote, e.g. '2.2.1.a'")
    row: int | None = Field(default=None, description="1-based data row (CSV/XLSX) of the quote")
    sheet: str | None = Field(default=None, description="XLSX sheet of the quote")
    url: str | None = Field(default=None, description="URL of a fetched page")


class FindingDraft(BaseModel):
    """One claim the model makes, citing evidence ids."""

    claim: str = Field(description="One sentence")
    label: str | None = Field(default=None, description="Specialist-specific label, if any")
    confidence: float = Field(description="Honest confidence from 0 to 1")
    evidence_ids: list[str] = Field(description="Evidence ids supporting the claim (M-ids or given E-ids)")
    entities: list[str] = Field(default_factory=list, description="Vendor, product and model names in the claim")


@lru_cache(maxsize=64)
def final_answer_model(result_model: type[BaseModel]) -> type[BaseModel]:
    """FinalAnswer wrapper for a Result model."""
    return create_model(
        f"FinalAnswer_{result_model.__module__.split('.')[-2] if '.' in result_model.__module__ else 'x'}",
        result=(result_model, Field(description="The structured result")),
        evidence=(list[EvidenceDraft], Field(default_factory=list, description="Every quote you cite")),
        findings=(list[FindingDraft], Field(default_factory=list, description="Key claims, each citing evidence")),
        status=(Literal["ok", "needs_review", "not_found"], Field(description="ok, needs_review or not_found")),
        reason=(str | None, Field(default=None, description="Why needs_review or not_found")),
        question_for_human=(str | None, Field(default=None, description="Specific question when needs_review")),
    )


FINAL_INSTRUCTIONS = (
    "Now give the final answer as one JSON object: `result` (the structured result), `evidence` (every quote you "
    "cite: new ids M1, M2, ... with source_id, the locator field that applies (page, section, row and sheet, or url) "
    "and a verbatim quote copied exactly from the source), `findings` (key claims, each citing evidence ids), "
    "`status` (ok, needs_review or not_found), and `reason` / `question_for_human` when the status is not ok. In "
    "`result`, put evidence ids (M-ids, or E-ids given to you) in every evidence_id field."
)


# ------------------------------------------------------------------ prompt building

def find_document_refs(obj: Any) -> list[DocumentRef]:
    """Every DocumentRef inside an input model (recursively)."""
    out: list[DocumentRef] = []
    if isinstance(obj, DocumentRef):
        out.append(obj)
    elif isinstance(obj, BaseModel):
        for name in type(obj).model_fields:
            out += find_document_refs(getattr(obj, name))
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out += find_document_refs(v)
    elif isinstance(obj, dict):
        for v in obj.values():
            out += find_document_refs(v)
    return out


def ingest_inputs(inp: BaseModel, ctx: RunContext) -> list[ingest.Document]:
    """Ingest every local document referenced by the input; URL refs are only allowed for web_fetch."""
    docs = []
    for ref in find_document_refs(inp):
        if ref.path or (ref.source_id and not ref.url):
            docs.append(ctx.ingest(ref))
        elif ref.url:
            ctx.allowed_urls.add(ref.url)
    return docs


def documents_block(docs: list[ingest.Document], query: str, budget_tokens: int) -> str:
    """Documents rendered for the prompt, sharing the token budget; large ones get a contents list + best units."""
    if not docs:
        return ""
    share = max(1000, budget_tokens // len(docs))
    parts = []
    for d in docs:
        if d.kind == "image":
            parts.append(f'<document source_id="{d.source_id}" title="{d.title}" kind="image">(image attached)</document>')
            continue
        units = ingest.select_units(d, query, share)
        parts.append(ingest.render_for_llm(d, units, toc=True))
    return "\n\n".join(parts)


def evidence_block(ctx: RunContext) -> str:
    """Pre-registered evidence (from Python) the model may cite by id."""
    if not ctx.evidence:
        return ""
    lines = [f'<evidence id="{e.id}" source_id="{e.source_id}" locator="{json.dumps(e.locator.model_dump(exclude_none=True))}">'
             f"{e.quote}</evidence>" for e in ctx.evidence]
    return "<given_evidence>\n" + "\n".join(lines) + "\n</given_evidence>"


def build_messages(inp: BaseModel, ctx: RunContext, docs: list[ingest.Document], task_note: str = "") -> list[dict]:
    """System prompt, then documents, then the task (input JSON, facts, given evidence)."""
    input_json = inp.model_dump_json(exclude_none=True)
    budget = config.max_input_tokens() - ingest.estimate_tokens(ctx.spec.prompt_text() + input_json) - 2000
    doc_text = documents_block(docs, input_json, max(2000, budget))
    task = [f"<input>\n{input_json}\n</input>"]
    if ctx.facts:
        task.append("<facts computed_by=\"python\">\n" + json.dumps(ctx.facts, default=str, ensure_ascii=False)
                    + "\n</facts>")
    ev = evidence_block(ctx)
    if ev:
        task.append(ev)
    if task_note:
        task.append(task_note)
    user_text = (doc_text + "\n\n" if doc_text else "") + "\n".join(task)
    images = [u.extra for d in docs if d.kind == "image" for u in d.units if u.extra.get("image_b64")]
    content: Any = user_text
    if images:
        content = [{"type": "text", "text": user_text}] + [
            {"type": "image_url", "image_url": {"url": f"data:{im['mime']};base64,{im['image_b64']}"}} for im in images]
    return [{"role": "system", "content": ctx.spec.prompt_text()}, {"role": "user", "content": content}]


# ------------------------------------------------------------------ tool phase and final phase

def tool_phase(messages: list[dict], tools: list[Tool], ctx: RunContext) -> list[dict]:
    """Run the tool loop until the model stops calling tools or max_turns is reached. Returns the messages."""
    schemas = [t.schema() for t in tools]
    by_name = {t.name: t for t in tools}
    for turn in range(int(ctx.spec.max_turns)):
        resp = ctx.llm(messages, tools=schemas)
        messages.append(resp.message)
        if not resp.tool_calls:
            break
        for call in resp.tool_calls:
            fn = call.get("function", {})
            tool = by_name.get(fn.get("name"))
            out = tool.run(fn.get("arguments") or "{}", ctx) if tool else {"error": f"unknown tool {fn.get('name')}"}
            text = result_text(out)
            ctx.log("tool_call", {"turn": turn, "name": fn.get("name"), "arguments": fn.get("arguments"),
                                  "result": text[:2048]})
            messages.append({"role": "tool", "tool_call_id": call.get("id"), "content": text})
    else:
        ctx.warn(f"tool loop stopped after max_turns={ctx.spec.max_turns}")
    return messages


def final_phase(messages: list[dict], ctx: RunContext) -> Final:
    """Ask for the FinalAnswer, then convert it into a Final with engine evidence ids."""
    wrapper = final_answer_model(ctx.spec.Result)
    msgs = messages + [{"role": "user", "content": FINAL_INSTRUCTIONS}]
    resp = ctx.llm(msgs, result_model=wrapper)
    if resp.parsed is None:
        reason = "model returned no answer" if resp.finish_reason != "length" else "model output was cut off"
        return Final(result=None, status="needs_review", reason=reason,
                     question="The model gave no usable answer; please review the input documents manually.")
    return convert_final(resp.parsed, ctx)


def convert_final(answer: BaseModel, ctx: RunContext) -> Final:
    """Register the model's evidence (renumbered), rewrite evidence ids in the result, build findings."""
    id_map: dict[str, str] = {e.id: e.id for e in ctx.evidence}
    for d in answer.evidence:
        loc = {k: getattr(d, k) for k in ("page", "section", "row", "sheet", "url") if getattr(d, k) is not None}
        id_map[d.id] = ctx.add_evidence(d.source_id, d.quote, loc)
    result = remap_evidence_ids(answer.result.model_dump(mode="json"), id_map, ctx)
    findings = [ctx.finding(f.claim, [id_map[i] for i in f.evidence_ids if i in id_map], f.confidence, f.label,
                            f.entities) for f in answer.findings]
    status = None if answer.status == "ok" else answer.status
    return Final(result=result, findings=findings, status=status, reason=answer.reason,
                 question=answer.question_for_human)


def remap_evidence_ids(obj: Any, id_map: dict[str, str], ctx: RunContext | None = None) -> Any:
    """Rewrite every value of a key ending in 'evidence_id' / 'evidence_ids' through id_map (unknown ids dropped)."""
    if isinstance(obj, list):
        return [remap_evidence_ids(v, id_map, ctx) for v in obj]
    if not isinstance(obj, dict):
        return obj
    out = {}
    for k, v in obj.items():
        if k.endswith("evidence_id") and isinstance(v, str):
            out[k] = id_map.get(v)
            if out[k] is None and ctx is not None:
                ctx.warn(f"result cites unknown evidence id {v!r}")
        elif k.endswith("evidence_ids") and isinstance(v, list):
            out[k] = [id_map[i] for i in v if isinstance(i, str) and i in id_map]
        else:
            out[k] = remap_evidence_ids(v, id_map, ctx)
    return out


def default_run(inp: BaseModel, ctx: RunContext) -> Final:
    """The standard path: ingest input documents, optional tool loop, one structured final answer."""
    docs = ingest_inputs(inp, ctx)
    messages = build_messages(inp, ctx, docs)
    tools = resolve_tools(ctx.spec.tools, ctx.spec.extra_tools())
    if ctx.profile == "private" and not config.env_flag("KAYA_PRIVATE_TOOLS"):
        tools = []  # private runs: Python retrieval puts the pages in the prompt; at most 2 LLM calls per run
    if tools and int(ctx.spec.max_turns) > 0:
        messages = tool_phase(messages, tools, ctx)
    return final_phase(messages, ctx)
