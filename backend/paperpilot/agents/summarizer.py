"""Summarizer: parallel map-reduce over sections (LangGraph `Send`), or a single
pass over the user's selection."""

from __future__ import annotations

import asyncio
import operator
import weakref
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from pydantic import BaseModel, Field

from ..config import get_settings
from ..llm import get_llm
from ..store import get_store
from .heuristics import clip, sentences, top_sentences
from .state import PaperPilotState, artifact_card, emit_progress, new_id, with_activity

SKIP = {"front matter", "references", "bibliography", "acknowledgments", "acknowledgements"}


class SectionSummary(BaseModel):
    section: str
    page: int | None = None
    summary: str = Field(description="2-3 sentences.")
    key_points: list[str] = Field(default_factory=list, max_length=4)


class PaperDigest(BaseModel):
    tldr: str = Field(description="One-sentence takeaway.")
    problem: str
    contributions: list[str] = Field(max_length=5)
    method: str
    results: list[str] = Field(default_factory=list, max_length=5)
    limitations: list[str] = Field(default_factory=list, max_length=4)
    who_should_read: str = ""


class SummarizerState(PaperPilotState):
    section_summaries: Annotated[list[dict], operator.add]


class SectionInput(TypedDict):
    title: str
    page: int
    text: str
    paper_title: str


def offline_section(s: SectionInput) -> SectionSummary:
    key = top_sentences(s["text"], n=3)
    return SectionSummary(section=s["title"], page=s["page"], summary=" ".join(key[:2]), key_points=key[1:3])


def offline_digest(abstract: str, parts: list[dict]) -> PaperDigest:
    find = lambda *names: next((p for p in parts if any(n in p["section"].lower() for n in names)), None)  # noqa: E731
    method, results, limits = find("method", "approach", "model"), find("experiment", "result", "evaluation"), find("limitation", "discussion")
    abs_sents = sentences(abstract) or [p["summary"] for p in parts[:2]]
    return PaperDigest(
        tldr=abs_sents[0] if abs_sents else "",
        problem=(find("introduction") or {"summary": abs_sents[0] if abs_sents else ""})["summary"],
        contributions=abs_sents[1:4],
        method=(method or {"summary": ""})["summary"],
        results=(results or {"key_points": []})["key_points"] or ([results["summary"]] if results else []),
        limitations=[limits["summary"]] if limits else [],
        who_should_read="",
    )


async def plan_sections(state: SummarizerState, config: RunnableConfig) -> dict:
    await emit_progress(config, state, "summarizer", "Summarizing sections in parallel")
    return {}


def fan_out(state: SummarizerState) -> list[Send] | str:
    paper = get_store().get(state["paper_id"])
    task = ((state.get("step") or {}).get("task") or "").lower()
    if state.get("selection") and ("select" in task or "this passage" in task or "highlight" in task):
        return "summarize_selection"
    sections = [s for s in paper.sections if s.title.lower().strip(" .:") not in SKIP and len(s.text) > 80][:14]
    if not sections:
        return "summarize_selection"
    return [Send("summarize_section", SectionInput(title=s.title, page=s.page, text=s.text[:6000], paper_title=paper.title)) for s in sections]


_slots: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = weakref.WeakKeyDictionary()


def section_slot() -> asyncio.Semaphore:
    """Caps the map step's parallel LLM calls (one semaphore per event loop), so a
    14-section paper doesn't fire 14 requests at once into a rate-limited provider."""
    loop = asyncio.get_running_loop()
    if loop not in _slots:
        _slots[loop] = asyncio.Semaphore(max(1, get_settings().summary_concurrency))
    return _slots[loop]


async def summarize_section(s: SectionInput, config: RunnableConfig) -> dict:
    async with section_slot():
        result = await get_llm().structured(
            SectionSummary,
            [("system", f"Summarize one section of the paper \"{s['paper_title']}\" for a busy researcher. Keep numbers exact."),
             ("user", f"Section: {s['title']} (page {s['page']})\n\n{s['text']}")],
            fallback=lambda: offline_section(s),
            config=config,
        )
    result.section, result.page = s["title"], s["page"]
    return {"section_summaries": [result.model_dump()]}


async def reduce_summary(state: SummarizerState, config: RunnableConfig) -> dict:
    paper = get_store().get(state["paper_id"])
    order = {s.title: i for i, s in enumerate(paper.sections)}
    parts = sorted(state.get("section_summaries") or [], key=lambda p: order.get(p["section"], 999))
    joined = "\n".join(f"## {p['section']} (p.{p['page']})\n{p['summary']}\n" + "\n".join(f"- {k}" for k in p["key_points"]) for p in parts)
    digest = await get_llm().structured(
        PaperDigest,
        [("system", "Combine the section summaries into a structured digest of the paper. Be specific and keep numbers exact."),
         ("user", f"Paper: {paper.title}\nAbstract: {paper.abstract or '(none)'}\n\n{joined}")],
        fallback=lambda: offline_digest(paper.abstract or "", parts),
        config=config,
        fast=False,
    )
    artifact = {"id": new_id("sum"), "scope": "paper", "title": paper.title, **digest.model_dump(), "sections": parts}
    return _finish(state, artifact, digest)


async def summarize_selection(state: SummarizerState, config: RunnableConfig) -> dict:
    text = state.get("selection") or ""
    s = SectionInput(title="Selected passage", page=state.get("current_page") or 1, text=text, paper_title="")
    part = await summarize_section(s, config)
    p = part["section_summaries"][0]
    digest = PaperDigest(tldr=p["summary"], problem="", contributions=p["key_points"], method="", results=[], limitations=[])
    artifact = {"id": new_id("sum"), "scope": "selection", "title": "Selected passage", **digest.model_dump(), "sections": [p]}
    return _finish(state, artifact, digest)


def _finish(state: dict, artifact: dict, digest: PaperDigest) -> dict:
    lines = [f"**TL;DR:** {digest.tldr}"]
    if digest.contributions:
        lines.append("\n**Key contributions**\n" + "\n".join(f"- {c}" for c in digest.contributions))
    if digest.results:
        lines.append("\n**Results**\n" + "\n".join(f"- {r}" for r in digest.results))
    return {
        "messages": [AIMessage("\n".join(lines)), *artifact_card("summary", artifact["id"], clip(artifact["title"], 60))],
        "summary": artifact,
        "activity": with_activity(state, "summarizer", "done", f"Summarized {len(artifact['sections'])} section(s)"),
    }


def build_summarizer():
    g = StateGraph(SummarizerState)
    g.add_node("plan_sections", plan_sections)
    g.add_node("summarize_section", summarize_section)
    g.add_node("reduce_summary", reduce_summary)
    g.add_node("summarize_selection", summarize_selection)
    g.add_edge(START, "plan_sections")
    g.add_conditional_edges("plan_sections", fan_out, ["summarize_section", "summarize_selection"])
    g.add_edge("summarize_section", "reduce_summary")
    g.add_edge("reduce_summary", END)
    g.add_edge("summarize_selection", END)
    return g.compile()
