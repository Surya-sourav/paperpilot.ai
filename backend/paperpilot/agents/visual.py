"""Visual Explainer: turns a concept, method or passage into visuals the UI animates:
a Mermaid diagram, concept cards, a step-by-step walkthrough and (when the
paper reports numbers) a chart.
"""

from __future__ import annotations

import re
from typing import Literal

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command
from pydantic import BaseModel, Field

from ..llm import get_llm
from ..retrieval import index_for
from ..store import get_store
from .heuristics import acronyms, clip, sentences, top_sentences
from .state import PaperPilotState, artifact_card, emit_progress, new_id, with_activity

MERMAID_STARTS = ("flowchart", "graph", "sequenceDiagram", "mindmap", "timeline", "stateDiagram", "classDiagram")


class Concept(BaseModel):
    term: str
    explanation: str = Field(description="Plain-language explanation, 1-2 sentences.")
    analogy: str | None = Field(default=None, description="Optional everyday analogy.")
    page: int | None = None


class WalkStep(BaseModel):
    title: str
    detail: str


class ChartPoint(BaseModel):
    label: str
    value: float


class ChartSeries(BaseModel):
    name: str
    points: list[ChartPoint]


class Chart(BaseModel):
    title: str
    kind: Literal["bar", "line"] = "bar"
    x_label: str = ""
    y_label: str = ""
    series: list[ChartSeries]


class VisualExplanation(BaseModel):
    title: str
    summary: str = Field(description="2-3 sentence intuitive explanation.")
    mermaid: str = Field(description="A valid Mermaid diagram (flowchart TD/LR, sequenceDiagram, mindmap or timeline). Quote node labels.")
    concepts: list[Concept] = Field(default_factory=list, max_length=6)
    steps: list[WalkStep] = Field(default_factory=list, max_length=7)
    chart: Chart | None = Field(default=None, description="Only if the source reports comparable numbers; values must come from the source.")


SYSTEM = """You are the Visual Explainer. Turn the excerpt of the paper "{title}" into a visual explanation for a smart reader new to the field.
Rules: the Mermaid diagram must be syntactically valid. Prefer `flowchart TD`. Give every node a short id and a quoted label,
e.g. `A["Query"] --> B["Router (top-2 experts)"]`; never use a quoted string as a node id; avoid parentheses outside quotes;
keep it to at most 12 nodes. Concepts are the 3-6 terms a newcomer must know. Steps walk through the mechanism in order.
Only add a chart when the excerpt gives numbers that can be compared, using exactly those numbers."""


def _label(text: str, n: int = 48) -> str:
    return clip(re.sub(r"[\"`\[\]{}()<>|#;]", "", text), n)


# A link/arrow at the end of a line prefix: `-->`, `---`, `==>`, `-.->`, `--o`, `<-->`, `~~~`, or `|edge text|`.
_LINK_END = re.compile(r"(?:<?-{2,}[->ox]|<?={2,}[=>ox]|-\.+-?>?|~~~|\|)\s*$")
_NODE_ID = re.compile(r"[A-Za-z0-9_\-]")


def _repair_flowchart_line(line: str, ids: dict[str, str]) -> str:
    """Models often write `"Question" --> "Router (top-2)"`: quoted strings used as node ids,
    which Mermaid rejects. Give each such label an id: `q1["Question"] --> q2["Router (top-2)"]`.
    Quotes inside shapes (`A["x"]`), edge labels (`-->|"x"|`, `-- "x" -->`) and
    `subgraph "x"` are left alone."""
    out: list[str] = []
    depth = 0  # inside [ ( { shape brackets
    in_pipe = False  # inside |edge text|
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == '"':
            end = line.find('"', i + 1)
            if end == -1:
                out.append(line[i:])
                break
            label = line[i + 1 : end]
            prefix = "".join(out)
            before = prefix.rstrip()
            bare = (
                depth == 0
                and not in_pipe
                and not (prefix and _NODE_ID.match(prefix[-1]))  # A"x" / part of an id
                and not (prefix.endswith(">") and len(prefix) > 1 and _NODE_ID.match(prefix[-2]))  # A>"x"] shape
                and (before == "" or before.endswith("&") or bool(_LINK_END.search(before)))
            )
            if bare:
                node = ids.setdefault(label, f"q{len(ids) + 1}")
                out.append(f'{node}["{label}"]')
            else:
                out.append(line[i : end + 1])
            i = end + 1
            continue
        if ch in "[({":
            depth += 1
        elif ch in "])}" and depth > 0:
            depth -= 1
        elif ch == "|" and depth == 0:
            in_pipe = not in_pipe
        out.append(ch)
        i += 1
    return "".join(out)


_UNQUOTED_SQUARE = re.compile(r"(\b[\w\-]+)\[(?![\[(/\\\"])([^\[\]\"]*?)\](?!\])")


def repair_mermaid(code: str) -> str:
    lines = code.splitlines()
    if not lines or not lines[0].strip().startswith(("flowchart", "graph")):
        return code
    ids: dict[str, str] = {}
    fixed = [lines[0]]
    for line in lines[1:]:
        stripped = line.strip()
        if not stripped or stripped.startswith(("%%", "classDef", "class ", "style ", "linkStyle", "click ", "subgraph", "end", "direction")):
            fixed.append(line)
            continue
        line = _repair_flowchart_line(line, ids).replace("\\n", "<br/>")  # literal \n in labels
        # A[Router (top-2)] -> A["Router (top-2)"]: unquoted labels with special characters break the parser.
        line = _UNQUOTED_SQUARE.sub(
            lambda m: f'{m.group(1)}["{m.group(2)}"]' if re.search(r"[()<>{}|#;:&,]", m.group(2)) else m.group(0), line
        )
        fixed.append(line)
    return "\n".join(fixed)


def sanitize_mermaid(code: str) -> str | None:
    code = re.sub(r"^```(?:mermaid)?\s*|\s*```$", "", code.strip())
    first = code.strip().splitlines()[0].strip() if code.strip() else ""
    if not first.startswith(MERMAID_STARTS) or len(code) > 4000:
        return None
    return repair_mermaid(code.strip())


def numeric_chart(text: str) -> Chart | None:
    """'X reaches 48.7 on NQ versus 44.6 for DPR, 69.2 on TriviaQA versus 66.1' -> grouped bars."""
    text = re.sub(r"\s+", " ", text)
    pairs = re.findall(r"(\d+(?:\.\d+)?) on ([A-Z][\w\-]*(?: [A-Z][\w\-]*)*) versus (\d+(?:\.\d+)?)", text)
    if len(pairs) < 2:
        return None
    m = re.search(r"versus \d+(?:\.\d+)? for ([A-Z][\w\-]+)", text)
    baseline = m.group(1) if m else "Baseline"
    subj = re.search(r"\b([A-Z]{2,})\s+(?:reaches|achieves|obtains|scores|gets)", text)
    return Chart(
        title="Reported results",
        x_label="Benchmark",
        y_label="Score",
        series=[
            ChartSeries(name=subj.group(1) if subj else "Proposed", points=[ChartPoint(label=b, value=float(a)) for a, b, _ in pairs]),
            ChartSeries(name=baseline, points=[ChartPoint(label=b, value=float(c)) for _, b, c in pairs]),
        ],
    )


def clean_topic(topic: str) -> str:
    t = re.sub(r"^(please\s+)?(can you\s+)?(draw|make|create|build|show( me)?|give( me)?|visuali[sz]e|explain|illustrate)\s+", "", topic.strip(), flags=re.I)
    t = re.sub(r"^(an?\s+)?(visual\s+)?(diagram|flow ?chart|chart|picture|mind ?map|visual(ization)?)\s+(of|for|showing)\s+", "", t, flags=re.I)
    t = re.sub(r"^the\s+", "", t, flags=re.I).strip(" ?.")
    return t[:1].upper() + t[1:] if t else ""


def offline_visual(topic: str, excerpt: str, paper_title: str, outline: list[str], page: int | None, full_text: str = "") -> VisualExplanation:
    excerpt = re.sub(r"\(p\.\d+, [^)]*\)\s*", "", excerpt)
    topic = clean_topic(topic)
    key = top_sentences(excerpt, topic, n=5)
    steps = [WalkStep(title=f"Step {i + 1}", detail=s) for i, s in enumerate(key)]
    nodes = [f'    A["{_label(topic or paper_title)}"]']
    for i, s in enumerate(key[:6]):
        nodes.append(f'    N{i}["{_label(s, 52)}"]')
    edges = ["    A --> N0"] + [f"    N{i} --> N{i + 1}" for i in range(min(len(key), 6) - 1)]
    if len(key) < 2:  # fall back to the paper's structure
        nodes = [f'    S{i}["{_label(t)}"]' for i, t in enumerate(outline[:8])]
        edges = [f"    S{i} --> S{i + 1}" for i in range(len(nodes) - 1)]
    concepts = [Concept(term=a, explanation=f"Short for “{e}”.", page=page) for a, e in acronyms(excerpt)[:4]]
    return VisualExplanation(
        title=clip(topic or paper_title, 80),
        summary=" ".join(key[:2]) or clip(excerpt, 300),
        mermaid="flowchart TD\n" + "\n".join(nodes + edges),
        concepts=concepts,
        steps=steps,
        chart=numeric_chart(excerpt) or (numeric_chart(full_text) if re.search(r"result|score|accura|perform|benchmark|compar", topic, re.I) else None),
    )


async def visual_explainer(state: PaperPilotState, config: RunnableConfig) -> Command:
    step = state.get("step") or {}
    topic = step.get("task") or ""
    selection = state.get("selection")
    paper = get_store().get(state["paper_id"])
    activity = await emit_progress(config, state, "visual_explainer", "Reading the relevant passages")

    if selection:
        excerpt, page = selection, state.get("current_page")
    else:
        hits = index_for(paper).search(topic or paper.title, k=4)
        chunks = [c for c, _ in hits] or paper.chunks[:3]
        excerpt = "\n\n".join(f"(p.{c.page}, {c.section}) {c.text}" for c in chunks)
        page = chunks[0].page if chunks else None

    await emit_progress(config, {**state, "activity": activity}, "visual_explainer", "Designing the diagram")
    visual = await get_llm().structured(
        VisualExplanation,
        [("system", SYSTEM.format(title=paper.title)), ("user", f"Explain visually: {topic or 'the selected passage'}\n\nExcerpt:\n{excerpt[:9000]}")],
        fallback=lambda: offline_visual(topic, excerpt, paper.title, paper.outline(), page, "\n".join(paper.pages)),
        config=config,
        fast=False,
    )
    mermaid = sanitize_mermaid(visual.mermaid)
    if mermaid is None:  # invalid diagram from the model -> deterministic one
        mermaid = offline_visual(topic, excerpt, paper.title, paper.outline(), page).mermaid

    artifact = {"id": new_id("vis"), **visual.model_dump(), "mermaid": mermaid, "page": page, "topic": topic}
    visuals = [*(state.get("visuals") or []), artifact][-10:]
    activity = with_activity({"activity": activity}, "visual_explainer", "done", f"Built “{clip(visual.title, 40)}”")
    return Command(
        goto="dispatch",
        update={
            "messages": [AIMessage(f"**{visual.title}**\n\n{visual.summary}"), *artifact_card("visual", artifact["id"], visual.title)],
            "visuals": visuals,
            "activity": activity,
        },
    )


__all__ = ["visual_explainer", "VisualExplanation", "sanitize_mermaid", "sentences"]
