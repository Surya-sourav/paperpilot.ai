"""End-to-end graph runs in offline mode (no LLM key, no network)."""

import httpx
import pytest
import respx
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from paperpilot.agents import build_graph
from paperpilot.agents.citations import set_scholar
from paperpilot.agents.supervisor import keyword_plan, parse_command
from paperpilot.integrations.scholar import ScholarService


async def run(graph, paper, text, thread="t", **state):
    return await graph.ainvoke(
        {"messages": [HumanMessage(text)], "paper_id": paper.id, **state},
        {"configurable": {"thread_id": thread}},
    )


def cards(out):
    return [m.tool_calls[0]["args"]["kind"] for m in out["messages"] if getattr(m, "tool_calls", None)]


def test_routing_rules():
    assert parse_command("/podcast make it fun") == ("podcaster", "make it fun")
    assert [s.agent for s in keyword_plan("summarize it and draw a diagram").steps] == ["summarizer", "visual_explainer"]
    assert keyword_plan("what is the loss function?").steps[0].agent == "reader"
    assert keyword_plan("find related papers").steps[0].agent == "citation_scout"


async def test_no_paper_prompts_upload(store):
    out = await build_graph(InMemorySaver()).ainvoke({"messages": [HumanMessage("hi")]}, {"configurable": {"thread_id": "x"}})
    assert "Upload a paper" in out["messages"][-1].content


async def test_reader_cites_pages(paper):
    out = await run(build_graph(InMemorySaver()), paper, "How much does SMR improve exact match on Natural Questions?")
    assert "48.7" in out["messages"][-3].content and "[S" in out["messages"][-3].content
    assert out["sources"] and all(s["page"] for s in out["sources"])
    assert cards(out) == ["sources"]


async def test_summarizer_map_reduce(paper):
    out = await run(build_graph(InMemorySaver()), paper, "/summarize")
    assert out["summary"]["scope"] == "paper" and len(out["summary"]["sections"]) >= 5
    assert out["summary"]["tldr"]


async def test_visual_explainer_builds_valid_diagram_and_chart(paper):
    out = await run(build_graph(InMemorySaver()), paper, "/visualize the results")
    vis = out["visuals"][-1]
    assert vis["mermaid"].startswith("flowchart")
    assert vis["chart"]["series"][0]["points"][0]["value"] == 48.7


async def test_magic_select_notes(paper):
    g = build_graph(InMemorySaver())
    out = await run(g, paper, "/notes")
    assert "Select a passage" in out["messages"][-1].content
    out = await run(g, paper, "/notes", selection="Sparse Mixture Retrieval (SMR) routes each query to expert indexes. It improves exact match by 4.1 points.", current_page=1)
    assert out["notes"][-1]["markdown"].startswith("## ") and "SMR" in out["notes"][-1]["markdown"]


async def test_podcast_two_hosts(paper):
    out = await run(build_graph(InMemorySaver()), paper, "/podcast")
    speakers = {s["speaker"] for s in out["podcast"]["segments"]}
    assert speakers == {"Maya", "Dr. Rao"}


async def test_multi_agent_plan_and_memory(paper):
    g = build_graph(InMemorySaver())
    out = await run(g, paper, "summarize this and make a diagram of the method", thread="m")
    assert cards(out) == ["summary", "visual"]
    out = await run(g, paper, "what datasets are evaluated?", thread="m")
    assert len([m for m in out["messages"] if m.type == "human"]) == 2  # thread memory kept


S2 = "https://api.semanticscholar.org"
CR = "https://api.crossref.org"


@respx.mock
async def test_citation_scout_selection_resolves_real_works(paper):
    # Semantic Scholar is throttled; Crossref + arXiv verify the cited entries.
    respx.get(url__startswith=S2).mock(return_value=httpx.Response(429))
    respx.get(url__regex=r"https://export\.arxiv\.org/api/query.*id_list=2005\.11401.*").mock(
        return_value=httpx.Response(200, text="""<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/2005.11401v4</id>
        <title>Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks</title><published>2020-05-22T00:00:00Z</published>
        <summary>We explore RAG models.</summary><author><name>Patrick Lewis</name></author></entry></feed>""")
    )
    respx.get(url__startswith=f"{CR}/works").mock(
        return_value=httpx.Response(200, json={"message": {"items": [{"DOI": "10.5555/borgeaud", "title": ["Improving language models by retrieving from trillions of tokens"],
                                                                     "author": [{"given": "Sebastian", "family": "Borgeaud"}], "issued": {"date-parts": [[2022]]}, "URL": "https://doi.org/10.5555/borgeaud"}]}})
    )
    set_scholar(ScholarService(client=httpx.AsyncClient()))
    try:
        out = await run(build_graph(InMemorySaver()), paper, "/cite", selection="Retrieval-augmented generation grounds answers in documents [2, 3].")
    finally:
        set_scholar(None)
    cit = out["citations"]
    assert cit["mode"] == "in_selection"
    titles = [i["title"] for i in cit["items"]]
    assert titles[0].startswith("Retrieval-Augmented Generation") and cit["items"][0]["source"] == "arxiv"
    assert titles[1].startswith("Improving language models") and cit["items"][1]["verified"]
    assert all(i["url"] for i in cit["items"])


@respx.mock
async def test_citation_scout_references_from_semantic_scholar(paper):
    work = lambda pid, title, cites, infl: {  # noqa: E731
        "isInfluential": infl, "contexts": [f"context for {title}"], "intents": ["methodology"],
        "citedPaper": {"paperId": pid, "title": title, "year": 2020, "authors": [{"name": "A"}], "citationCount": cites, "externalIds": {}},
    }
    respx.get(f"{S2}/graph/v1/paper/ARXIV:2403.01234").mock(return_value=httpx.Response(200, json={"paperId": "me", "title": "Sparse Mixture Retrieval"}))
    respx.get(f"{S2}/graph/v1/paper/me/references").mock(return_value=httpx.Response(200, json={"data": [work("a", "Low impact", 10, False), work("b", "Key influence", 50, True)]}))
    set_scholar(ScholarService(client=httpx.AsyncClient()))
    try:
        out = await run(build_graph(InMemorySaver()), paper, "/cite show the key references")
    finally:
        set_scholar(None)
    items = out["citations"]["items"]
    assert [i["title"] for i in items] == ["Key influence", "Low impact"]  # influential first
    assert items[0]["why"].startswith("The paper cites it here")
