"""Podcaster: a two-host episode script. Audio is synthesized on demand by the
/podcast/audio endpoint, one voice per host."""

from __future__ import annotations

from typing import Literal

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command
from pydantic import BaseModel, Field

from ..llm import get_llm
from ..store import get_store
from .heuristics import clip, top_sentences
from .state import PaperPilotState, artifact_card, emit_progress, new_id, with_activity

HOSTS = [{"name": "Maya", "role": "host"}, {"name": "Dr. Rao", "role": "expert"}]


class Segment(BaseModel):
    speaker: Literal["Maya", "Dr. Rao"]
    text: str = Field(description="Spoken text: no markdown, no stage directions.")


class Episode(BaseModel):
    title: str
    segments: list[Segment] = Field(min_length=4, max_length=24)


SYSTEM = """Write a lively, accurate podcast episode (about 4-6 minutes spoken) about the paper "{title}".
Maya is a curious host who asks what a smart non-specialist would ask; Dr. Rao is an expert who explains with
analogies and concrete numbers from the paper. Cover: the problem, the key idea, how it works, results,
limitations, why it matters. Plain spoken English only: no markdown, symbols, citations or speaker labels inside text."""


def offline_episode(title: str, sections: list[tuple[str, str]], summary: dict | None) -> Episode:
    segs = [Segment(speaker="Maya", text=f"Welcome back! Today we're unpacking the paper {title}. Dr. Rao, what's it about?")]
    if summary and summary.get("tldr"):
        segs.append(Segment(speaker="Dr. Rao", text=summary["tldr"]))
    for name, text in sections[:6]:
        key = top_sentences(text, n=2)
        if not key:
            continue
        clean = name.lstrip("0123456789. ")
        segs.append(Segment(speaker="Maya", text=f"What does the {clean.lower()} part tell us?"))
        segs.append(Segment(speaker="Dr. Rao", text=" ".join(key)))
    segs.append(Segment(speaker="Maya", text="Fascinating. Thanks for walking us through it!"))
    return Episode(title=f"Inside: {clip(title, 70)}", segments=segs[:24])


async def podcaster(state: PaperPilotState, config: RunnableConfig) -> Command:
    paper = get_store().get(state["paper_id"])
    activity = await emit_progress(config, state, "podcaster", "Writing the episode script")
    sections = [(t, x) for t, x in paper.section_text(3000) if t.lower() not in {"front matter", "references"}]
    summary = state.get("summary")
    material = "\n\n".join(f"## {t}\n{x}" for t, x in sections)[:14000]
    if summary and summary.get("scope") == "paper":
        material = f"Digest: {summary.get('tldr')}\nContributions: {summary.get('contributions')}\n\n" + material
    episode = await get_llm().structured(
        Episode,
        [("system", SYSTEM.format(title=paper.title)), ("user", material)],
        fallback=lambda: offline_episode(paper.title, sections, summary),
        config=config,
        fast=False,
    )
    words = sum(len(s.text.split()) for s in episode.segments)
    artifact = {"id": new_id("pod"), "title": episode.title, "hosts": HOSTS, "segments": [s.model_dump() for s in episode.segments], "minutes": round(words / 150, 1)}
    return Command(
        goto="dispatch",
        update={
            "messages": [AIMessage(f"Your episode **{episode.title}** is ready (~{artifact['minutes']} min). Use **Generate audio** on the card to listen."),
                         *artifact_card("podcast", artifact["id"], episode.title)],
            "podcast": artifact,
            "activity": with_activity({"activity": activity}, "podcaster", "done", f"{len(episode.segments)} segments"),
        },
    )
