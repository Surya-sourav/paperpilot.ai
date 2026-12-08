"""Supervisor: turns the user's message into a plan of sub-agent steps.

Slash commands (sent by the UI's buttons) route deterministically, everything
else is planned by the model (or by keyword rules when offline). A plan may
chain up to three agents, e.g. "explain the method with a diagram and find
related work" -> visual_explainer, then citation_scout.
"""

from __future__ import annotations

import re

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command
from pydantic import BaseModel, Field

from ..llm import get_llm
from ..store import PaperNotFound, get_store
from .state import AGENTS, AgentName, PaperPilotState, history_for_llm, last_user_text, with_activity

COMMANDS: dict[str, str] = {
    "/ask": "reader",
    "/cite": "citation_scout",
    "/citations": "citation_scout",
    "/visualize": "visual_explainer",
    "/explain": "visual_explainer",
    "/summarize": "summarizer",
    "/notes": "note_taker",
    "/magic": "note_taker",
    "/podcast": "podcaster",
}

KEYWORD_RULES: list[tuple[str, str]] = [
    (r"\b(cite[sd]?|citations?|references?|bibliograph|related (work|papers?)|similar papers?|prior work|who (cites|built on)|find (papers|work|studies)|literature)\b", "citation_scout"),
    (r"\b(diagram|visuali[sz]e|visual|draw|flow ?chart|illustrate|mind ?map|chart|graph it|show me how)\b", "visual_explainer"),
    (r"\b(summari[sz]e|summary|tl;?dr|overview|key (points|takeaways)|gist)\b", "summarizer"),
    (r"\b(notes?|study notes|magic select|flashcards?)\b", "note_taker"),
    (r"\b(podcast|audio|listen|narrat)\b", "podcaster"),
]


class Step(BaseModel):
    agent: AgentName
    task: str = Field(description="What this agent should do, phrased as an instruction.")


class Plan(BaseModel):
    steps: list[Step] = Field(min_length=1, max_length=3)


SYSTEM = """You are the supervisor of PaperPilot, a team of agents that help a user read ONE research paper.
Decide which agent(s) handle the user's latest message. Agents:
- reader: answers questions about the paper's content with page-cited evidence. Default choice.
- citation_scout: finds and verifies real cited/related papers (references, cited-by, related work, papers on a topic, what a [12]-style citation refers to).
- visual_explainer: explains a concept, method or passage visually (diagram, concept cards, step-by-step walkthrough, chart of results).
- summarizer: summarizes the whole paper or a selected passage.
- note_taker: turns the selected passage into study notes.
- podcaster: writes a two-host podcast episode about the paper.
Use 1 step for most messages. Chain 2-3 steps only when the user clearly asks for several things.
Paper: "{title}". The user {selection}."""


def parse_command(text: str) -> tuple[str | None, str]:
    m = re.match(r"^(/[a-z]+)\b\s*(.*)$", text.strip(), re.S)
    if m and m.group(1) in COMMANDS:
        return COMMANDS[m.group(1)], m.group(2).strip()
    return None, text


def keyword_plan(text: str) -> Plan:
    hits = []
    for pattern, agent in KEYWORD_RULES:
        m = re.search(pattern, text, re.I)
        if m and agent not in [a for _, a in hits]:
            hits.append((m.start(), agent))
    agents = [a for _, a in sorted(hits)] or ["reader"]
    return Plan(steps=[Step(agent=a, task=text) for a in agents[:3]])


async def supervisor(state: PaperPilotState, config: RunnableConfig) -> Command:
    text = last_user_text(state)
    paper_id = state.get("paper_id")
    paper = None
    if paper_id:
        try:
            paper = get_store().get(paper_id)
        except PaperNotFound:
            paper = None
    if paper is None:
        return Command(
            goto="__end__",
            update={"messages": [AIMessage("Upload a paper first (or pick one from your library), then ask me anything about it.")]},
        )

    agent, rest = parse_command(text)
    if agent:
        plan = Plan(steps=[Step(agent=agent, task=rest or text)])  # type: ignore[arg-type]
    else:
        selection = state.get("selection")
        prompt = SYSTEM.format(
            title=paper.title,
            selection=f'has selected this passage: "{selection[:600]}"' if selection else "has not selected any text",
        )
        plan = await get_llm().structured(
            Plan,
            [("system", prompt), *history_for_llm(state.get("messages") or [], 6)],
            fallback=lambda: keyword_plan(text),
            config=config,
        )
    steps = [s.model_dump() for s in plan.steps if s.agent in AGENTS][:3] or [{"agent": "reader", "task": text}]
    detail = " → ".join(s["agent"].replace("_", " ") for s in steps)
    return Command(
        goto="dispatch",
        update={"plan": steps, "step": None, "activity": with_activity({}, "supervisor", "done", f"Plan: {detail}")},
    )


def dispatch(state: PaperPilotState) -> Command:
    plan = list(state.get("plan") or [])
    if not plan:
        return Command(goto="__end__", update={"step": None})
    step, rest = plan[0], plan[1:]
    return Command(goto=step["agent"], update={"plan": rest, "step": step})
