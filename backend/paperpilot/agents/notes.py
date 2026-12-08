"""Note Taker (v1's "Magic Select"): the selected passage -> structured study notes."""

from __future__ import annotations

from datetime import datetime, timezone

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command
from pydantic import BaseModel, Field

from ..llm import get_llm
from ..store import get_store
from .heuristics import acronyms, clip, top_sentences
from .state import PaperPilotState, artifact_card, emit_progress, new_id, with_activity


class Definition(BaseModel):
    term: str
    meaning: str


class StudyNote(BaseModel):
    title: str
    summary: str
    key_points: list[str] = Field(max_length=6)
    definitions: list[Definition] = Field(default_factory=list, max_length=5)
    questions: list[str] = Field(default_factory=list, max_length=3, description="Questions worth exploring next.")


def offline_note(text: str) -> StudyNote:
    key = top_sentences(text, n=4)
    return StudyNote(
        title=clip(key[0] if key else text, 70),
        summary=" ".join(key[:2]) or clip(text, 300),
        key_points=key or [clip(text, 200)],
        definitions=[Definition(term=a, meaning=e) for a, e in acronyms(text)[:4]],
        questions=[],
    )


def to_markdown(n: StudyNote, page: int | None, quote: str) -> str:
    md = [f"## {n.title}", f"*Page {page}*" if page else "", "", n.summary, "", "**Key points**"]
    md += [f"- {p}" for p in n.key_points]
    if n.definitions:
        md += ["", "**Definitions**"] + [f"- **{d.term}**: {d.meaning}" for d in n.definitions]
    if n.questions:
        md += ["", "**Questions to explore**"] + [f"- {q}" for q in n.questions]
    md += ["", f"> {clip(quote, 400)}"]
    return "\n".join(line for line in md if line is not None)


async def note_taker(state: PaperPilotState, config: RunnableConfig) -> Command:
    selection = (state.get("selection") or "").strip()
    if not selection:
        return Command(goto="dispatch", update={"messages": [AIMessage("Select a passage in the PDF first, then press **Magic Select** and I'll turn it into study notes.")]})
    paper = get_store().get(state["paper_id"])
    page = state.get("current_page")
    activity = await emit_progress(config, state, "note_taker", "Writing study notes")
    note = await get_llm().structured(
        StudyNote,
        [("system", f"Turn a passage from the paper \"{paper.title}\" into concise, accurate study notes. Define jargon; keep numbers exact."),
         ("user", selection[:8000])],
        fallback=lambda: offline_note(selection),
        config=config,
        fast=False,
    )
    artifact = {
        "id": new_id("note"), "page": page, "quote": clip(selection, 600), "title": note.title,
        "markdown": to_markdown(note, page, selection), "created_at": datetime.now(timezone.utc).isoformat(),
    }
    return Command(
        goto="dispatch",
        update={
            "messages": [AIMessage(f"Added a note: **{note.title}**"), *artifact_card("note", artifact["id"], note.title)],
            "notes": [*(state.get("notes") or []), artifact],
            "activity": with_activity({"activity": activity}, "note_taker", "done", "Note added to your notebook"),
        },
    )
