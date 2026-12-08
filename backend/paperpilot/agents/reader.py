"""Paper Reader: grounded Q&A over the whole paper with page-level citations."""

from __future__ import annotations

import re

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command

from ..config import get_settings
from ..ingest.models import Paper
from ..llm import get_llm
from ..retrieval import index_for
from ..store import get_store
from .heuristics import clip, top_sentences
from .state import PaperPilotState, artifact_card, emit_progress, history_for_llm, new_id, with_activity

SYSTEM = """You are the Paper Reader, an expert research assistant helping a user understand the paper "{title}".
Answer ONLY from the numbered sources below, which are excerpts of the paper.
- Cite every factual claim with its source tag, e.g. [S2] or [S1][S3]. Never invent tags.
- If the sources do not contain the answer, say so plainly and suggest asking the Citation Scout to look beyond the paper.
- Explain jargon briefly. Prefer short paragraphs and bullet lists. Use LaTeX ($...$) for math.
Paper outline: {outline}

Sources:
{sources}"""


def gather_sources(paper: Paper, query: str, selection: str | None, page: int | None, k: int) -> list[dict]:
    sources: list[dict] = []
    if selection:
        sources.append({"tag": "S1", "chunk_id": None, "page": page, "section": "Your selection", "text": selection[:2500]})
    hits = index_for(paper).search(f"{query} {selection or ''}", k=k)
    chunks = [c for c, _ in hits]
    if len(chunks) < 2:  # broad questions ("what is this paper about?") -> abstract/intro
        chunks += [c for c in paper.chunks[:3] if c not in chunks]
    for c in chunks[:k]:
        sources.append({"tag": f"S{len(sources) + 1}", "chunk_id": c.id, "page": c.page, "section": c.section, "text": c.text})
    return sources


def offline_answer(question: str, sources: list[dict]) -> str:
    lines = []
    for src in sources[:3]:
        for sent in top_sentences(src["text"], question, n=1):
            lines.append(f"- {sent} [{src['tag']}]")
    if not lines:
        return "I couldn't find this in the paper. Try asking the Citation Scout to search related literature."
    return "Here is what the paper says (offline mode: extractive answer):\n\n" + "\n".join(lines)


async def reader(state: PaperPilotState, config: RunnableConfig) -> Command:
    step = state.get("step") or {}
    question = step.get("task") or ""
    paper = get_store().get(state["paper_id"])
    activity = await emit_progress(config, state, "reader", "Searching the paper for evidence")
    sources = gather_sources(paper, question, state.get("selection"), state.get("current_page"), get_settings().top_k)

    source_block = "\n\n".join(f"[{s['tag']}] (page {s['page']}, {s['section']})\n{s['text']}" for s in sources)
    system = SYSTEM.format(title=paper.title, outline=" | ".join(paper.outline()[:20]), sources=source_block)
    history = history_for_llm(state.get("messages") or [], 6)
    if history and isinstance(history[-1], HumanMessage):
        history = history[:-1]  # replaced by the cleaned task below (no raw /command)
    messages = [("system", system), *history, HumanMessage(question)]
    answer = await get_llm().text(messages, fallback=lambda: offline_answer(question, sources), config=config)

    cited = set(re.findall(r"\[(S\d+)\]", answer.content))
    shown = [s for s in sources if s["tag"] in cited] or sources[:3]
    sources_artifact = [
        {"id": new_id("src"), "tag": s["tag"], "page": s["page"], "section": s["section"], "snippet": clip(s["text"], 400), "text": s["text"]}
        for s in shown
    ]
    activity = with_activity({"activity": activity}, "reader", "done", f"Answered with {len(shown)} cited passages")
    return Command(
        goto="dispatch",
        update={
            "messages": [answer, *artifact_card("sources", "latest", f"{len(shown)} sources")],
            "sources": sources_artifact,
            "activity": activity,
        },
    )
