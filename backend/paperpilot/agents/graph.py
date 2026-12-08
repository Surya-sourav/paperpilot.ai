"""The PaperPilot graph.

    START -> supervisor -> dispatch -> {reader | citation_scout | visual_explainer |
                                        summarizer* | note_taker | podcaster} -> dispatch -> ... -> END
    (* summarizer is a map-reduce subgraph that fans out one task per section)
"""

from __future__ import annotations

from langgraph.graph import START, StateGraph

from .citations import citation_scout
from .notes import note_taker
from .podcast import podcaster
from .reader import reader
from .state import PaperPilotState
from .summarizer import build_summarizer
from .supervisor import dispatch, supervisor
from .visual import visual_explainer


def build_graph(checkpointer=None):
    g = StateGraph(PaperPilotState)
    g.add_node("supervisor", supervisor, destinations=("dispatch", "__end__"))
    g.add_node(
        "dispatch",
        dispatch,
        destinations=("reader", "citation_scout", "visual_explainer", "summarizer", "note_taker", "podcaster", "__end__"),
    )
    g.add_node("reader", reader, destinations=("dispatch",))
    g.add_node("citation_scout", citation_scout, destinations=("dispatch",))
    g.add_node("visual_explainer", visual_explainer, destinations=("dispatch",))
    g.add_node("summarizer", build_summarizer())
    g.add_node("note_taker", note_taker, destinations=("dispatch",))
    g.add_node("podcaster", podcaster, destinations=("dispatch",))
    g.add_edge(START, "supervisor")
    g.add_edge("summarizer", "dispatch")
    return g.compile(checkpointer=checkpointer)
