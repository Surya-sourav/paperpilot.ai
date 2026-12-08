"""Shared graph state.

The state is also the UI's state: CopilotKit/AG-UI streams it to the browser,
so every artifact an agent produces (sources, citations, visuals, summary,
notes, podcast) lives here and is rendered by the frontend. The browser
writes `paper_id`, `selection` and `current_page`.
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from copilotkit import CopilotKitState
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig

AgentName = Literal["reader", "citation_scout", "visual_explainer", "summarizer", "note_taker", "podcaster"]
AGENTS: tuple[str, ...] = AgentName.__args__  # type: ignore[attr-defined]

AGENT_LABELS = {
    "supervisor": "Supervisor",
    "reader": "Paper Reader",
    "citation_scout": "Citation Scout",
    "visual_explainer": "Visual Explainer",
    "summarizer": "Summarizer",
    "note_taker": "Note Taker",
    "podcaster": "Podcaster",
}


class PaperPilotState(CopilotKitState):
    # Written by the browser
    paper_id: str | None
    selection: str | None
    current_page: int | None
    # Supervisor bookkeeping
    plan: list[dict]
    step: dict | None
    activity: list[dict]
    # Artifacts rendered by the UI
    sources: list[dict]
    citations: dict | None
    visuals: list[dict]
    summary: dict | None
    notes: list[dict]
    podcast: dict | None


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def last_user_text(state: dict) -> str:
    for m in reversed(state.get("messages") or []):
        if isinstance(m, HumanMessage):
            content = m.content
            if isinstance(content, list):
                content = " ".join(b.get("text", "") for b in content if isinstance(b, dict))
            return str(content).strip()
    return ""


def history_for_llm(messages: list[BaseMessage], limit: int = 8) -> list[BaseMessage]:
    """Plain user/assistant turns only (no tool calls), safe for any provider."""
    out: list[BaseMessage] = []
    for m in messages:
        if isinstance(m, HumanMessage):
            out.append(HumanMessage(m.content))
        elif isinstance(m, AIMessage) and isinstance(m.content, str) and m.content.strip():
            out.append(AIMessage(m.content))
    return out[-limit:]


def artifact_card(kind: str, artifact_id: str, title: str) -> list[BaseMessage]:
    """A synthetic tool call the frontend renders as a rich card in the chat."""
    call_id = new_id("call")
    return [
        AIMessage(
            content="",
            tool_calls=[{"name": "show_artifact", "args": {"kind": kind, "id": artifact_id, "title": title}, "id": call_id}],
        ),
        ToolMessage(content=f"Displayed {kind} '{title}'.", tool_call_id=call_id, name="show_artifact"),
    ]


def with_activity(state: dict, agent: str, status: str, detail: str) -> list[dict]:
    activity = [a for a in (state.get("activity") or []) if a.get("agent") != agent]
    activity.append({"agent": agent, "label": AGENT_LABELS.get(agent, agent), "status": status, "detail": detail})
    return activity[-8:]


_SNAPSHOT_KEYS = (
    "paper_id", "selection", "current_page", "plan", "step", "activity", "sources",
    "citations", "visuals", "summary", "notes", "podcast",
)


async def emit_progress(config: RunnableConfig, state: dict, agent: str, detail: str, status: str = "running") -> list[dict]:
    """Push a progress line to the UI mid-node. The bridge treats the payload as a
    full state snapshot, so the current state is sent along with the new activity."""
    activity = with_activity(state, agent, status, detail)
    try:
        from copilotkit.langgraph import copilotkit_emit_state

        snapshot: dict[str, Any] = {k: state.get(k) for k in _SNAPSHOT_KEYS}
        snapshot["activity"] = activity
        await copilotkit_emit_state(config, snapshot)
    except Exception:  # no AG-UI run attached (tests, scripts)
        pass
    return activity
