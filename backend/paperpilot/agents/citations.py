"""Citation Scout: finds real, verified research works.

Modes
- in_selection: what do the [12] / (Smith et al., 2020) markers in the selected text refer to?
- references:   the paper's bibliography, ranked (influential first) with citation contexts
- cited_by:     newer papers that cite this one
- related:      recommendations + topic search
- search:       papers on a topic the user names

Candidates always come from Semantic Scholar / Crossref / arXiv. The model may only
rank and annotate candidates it was given; anything else it returns is dropped.
"""

from __future__ import annotations

import re
from typing import Literal
from urllib.parse import quote_plus

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command
from pydantic import BaseModel, Field

from ..ingest.models import Paper
from ..ingest.references import AUTHOR_YEAR_RE, NUMERIC_CITE_RE, resolve_citations
from ..integrations.scholar import ScholarResult, ScholarService, Work
from ..llm import get_llm
from ..store import get_store
from .heuristics import clip, keywords, sentences
from .state import PaperPilotState, artifact_card, emit_progress, new_id, with_activity

Mode = Literal["in_selection", "references", "cited_by", "related", "search"]


class CitationTask(BaseModel):
    mode: Mode
    queries: list[str] = Field(default_factory=list, description="1-3 short scholarly search queries (for related/search).")


class Annotation(BaseModel):
    id: str
    why: str = Field(description="One sentence: why this work matters to the user's request.")
    relation: Literal["foundation", "builds_on", "extends", "compares", "contrasts", "applies", "dataset_or_tool", "survey", "related"]


class Annotations(BaseModel):
    items: list[Annotation]


def heuristic_task(text: str, selection: str | None, paper: Paper) -> CitationTask:
    t = text.lower()
    if selection and (NUMERIC_CITE_RE.search(selection) or AUTHOR_YEAR_RE.search(selection)) and not re.search(r"\b(related|similar|cited by|who cites)\b", t):
        return CitationTask(mode="in_selection")
    if re.search(r"\b(cited by|who cites|citing|follow[- ]?up|later work|newer)\b", t):
        return CitationTask(mode="cited_by")
    m = re.search(r"\b(?:papers?|work|studies|research|literature)\s+(?:on|about|regarding)\s+(.+)", text, re.I)
    if m:
        return CitationTask(mode="search", queries=[m.group(1).strip(" ?.")[:120]])
    if re.search(r"\b(related|similar|alternatives?|like this)\b", t):
        return CitationTask(mode="related", queries=[" ".join(keywords(f"{paper.title} {paper.abstract or ''}", 6))])
    if selection:
        return CitationTask(mode="in_selection")
    return CitationTask(mode="references")


def scholar_search_url(title: str) -> str:
    return f"https://scholar.google.com/scholar?q={quote_plus(title)}"


def to_item(n: int, work: Work | None, raw_ref: str | None = None, ref_label: str | None = None) -> dict:
    if work is None:
        title = raw_ref or "Unknown reference"
        return {
            "id": new_id("w"), "n": n, "verified": False, "title": clip(title, 220), "authors": [], "year": None,
            "venue": None, "url": scholar_search_url(title), "pdf_url": None, "doi": None, "source": "unresolved",
            "citation_count": None, "influential": None, "contexts": [], "intents": [], "summary": None,
            "why": "Could not be matched to a database record; open the search link to check it manually.",
            "relation": "related", "reference": raw_ref, "reference_label": ref_label,
        }
    summary = work.tldr or (sentences(work.abstract or "")[:1] or [None])[0]
    return {
        "id": new_id("w"), "n": n, "verified": True, "title": work.title, "authors": work.authors[:6], "year": work.year,
        "venue": work.venue, "url": work.url or (f"https://doi.org/{work.doi}" if work.doi else None), "pdf_url": work.pdf_url,
        "doi": work.doi, "source": work.source, "citation_count": work.citation_count, "influential": work.influential,
        "contexts": [clip(c, 300) for c in work.contexts[:2]], "intents": work.intents, "summary": clip(summary or "", 320) or None,
        "why": None, "relation": "related", "reference": raw_ref, "reference_label": ref_label,
    }


def default_why(item: dict, mode: str) -> str:
    if item.get("contexts"):
        return f"The paper cites it here: “{item['contexts'][0]}”"
    if item.get("reference_label"):
        return f"Entry [{item['reference_label']}] of the paper's bibliography."
    if mode == "cited_by":
        return "A later paper that cites this one."
    return item.get("summary") or "Matched your request."


async def annotate(items: list[dict], request: str, paper: Paper, mode: str, config: RunnableConfig) -> None:
    verified = [i for i in items if i["verified"]][:10]
    for i in items:
        i["why"] = i.get("why") or default_why(i, mode)
    if not verified:
        return
    catalogue = "\n".join(
        f"- id={i['id']} | {i['title']} ({i['year'] or 'n.d.'}) | {clip(i.get('summary') or '', 200)} | cited in paper as: {clip((i.get('contexts') or [''])[0], 160)}"
        for i in verified
    )
    result = await get_llm().structured(
        Annotations,
        [
            ("system", "You annotate scholarly search results for a reader of the paper below. Use ONLY the ids listed. "
                       "For each, write one concrete sentence on why it matters to the request, and classify its relation to the paper."),
            ("user", f"Paper: {paper.title}\nRequest: {request}\nMode: {mode}\n\nCandidates:\n{catalogue}"),
        ],
        fallback=lambda: Annotations(items=[]),
        config=config,
    )
    by_id = {i["id"]: i for i in verified}
    for a in result.items:
        if a.id in by_id:  # ignore anything the model made up
            by_id[a.id]["why"] = a.why
            by_id[a.id]["relation"] = a.relation


def rank(works: list[Work], mode: str) -> list[Work]:
    if mode == "references":
        return sorted(works, key=lambda w: (not w.influential, -(w.citation_count or 0)))
    if mode == "cited_by":
        return sorted(works, key=lambda w: -(w.citation_count or 0))
    return works


_service: ScholarService | None = None


def get_scholar() -> ScholarService:
    global _service
    if _service is None:
        _service = ScholarService()
    return _service


def set_scholar(service: ScholarService | None) -> None:
    global _service
    _service = service


async def citation_scout(state: PaperPilotState, config: RunnableConfig) -> Command:
    step = state.get("step") or {}
    request = step.get("task") or ""
    selection = state.get("selection")
    store = get_store()
    paper = store.get(state["paper_id"])
    service = get_scholar()

    task = await get_llm().structured(
        CitationTask,
        [
            ("system", "Classify a citation request. in_selection = the user selected text with citation markers and wants to know what they refer to; "
                       "references = this paper's bibliography; cited_by = later papers citing this one; related = similar work; search = papers on a named topic. "
                       "Write 1-3 focused search queries for related/search."),
            ("user", f"Paper: {paper.title}\nRequest: {request}\nSelected text: {selection or '(none)'}"),
        ],
        fallback=lambda: heuristic_task(request, selection, paper),
        config=config,
    )
    if task.mode in ("related", "search") and not task.queries:
        task.queries = [request if task.mode == "search" else " ".join(keywords(f"{paper.title} {paper.abstract or ''}", 6))]

    activity = await emit_progress(config, state, "citation_scout", f"Mode: {task.mode.replace('_', ' ')} · querying Semantic Scholar")
    items: list[dict] = []
    notes: list[str] = []
    title = ""

    if task.mode == "in_selection":
        refs = resolve_citations(selection or "", paper.references)
        if refs:
            pairs = await service.resolve_references(refs)
            items = [to_item(n + 1, w, r.raw, r.label or str(r.index)) for n, (r, w) in enumerate(pairs)]
            title = f"Works cited in your selection ({len(items)})"
        else:
            notes.append("No citation markers matched the bibliography, so I searched for the selected claim instead.")
            task.mode, task.queries = "search", [" ".join(keywords(selection or request, 8))]

    if task.mode != "in_selection":
        result: ScholarResult
        if task.mode == "references":
            result = await service.references(paper)
            title = "Key references of this paper"
        elif task.mode == "cited_by":
            result = await service.cited_by(paper)
            title = "Papers that cite this work"
        elif task.mode == "related":
            result = await service.related(paper, task.queries)
            title = "Related work"
        else:
            result = await service.search(task.queries)
            title = f"Papers on “{clip(task.queries[0], 60)}”"
        notes += result.notes
        if result.resolved and result.resolved.source == "semantic_scholar" and not paper.s2_paper_id:
            paper.s2_paper_id = result.resolved.id
            store.save(paper)
        items = [to_item(n + 1, w) for n, w in enumerate(rank(result.works, task.mode)[:20])]

    await annotate(items, request, paper, task.mode, config)
    artifact = {"id": new_id("cit"), "title": title, "mode": task.mode, "request": request, "items": items, "notes": notes}

    verified = [i for i in items if i["verified"]]
    if items:
        lines = [f"**{title}**: {len(verified)} verified" + (f", {len(items) - len(verified)} unresolved" if len(items) > len(verified) else "") + "."]
        for i in items[:5]:
            link = f"[{i['title']}]({i['url']})" if i.get("url") else i["title"]
            lines.append(f"- {link} ({i.get('year') or 'n.d.'}): {i['why']}")
        text = "\n".join(lines)
    else:
        text = "I couldn't retrieve any works for that request right now. " + " ".join(notes)
    activity = with_activity({"activity": activity}, "citation_scout", "done", f"{len(verified)} verified works")
    return Command(
        goto="dispatch",
        update={
            "messages": [AIMessage(text), *artifact_card("citations", artifact["id"], title or "Citations")],
            "citations": artifact,
            "activity": activity,
        },
    )
