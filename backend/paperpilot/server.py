"""FastAPI app: REST endpoints for papers/audio/export + the AG-UI agent endpoint.

Run:  uvicorn paperpilot.server:app --reload --port 8000
"""

from __future__ import annotations

import logging
from contextlib import AsyncExitStack, asynccontextmanager

import markdown as md
import pymupdf as fitz
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from . import __version__
from .agents import build_graph
from .config import get_settings
from .ingest.models import PaperSummary, Reference
from .store import PaperNotFound, get_store
from .tts import TTSUnavailable, synthesize

log = logging.getLogger("paperpilot")
logging.basicConfig(level=logging.INFO)

AGENT_NAME = "paperpilot"


async def make_checkpointer(stack: AsyncExitStack):
    settings = get_settings()
    if settings.checkpointer == "sqlite":
        try:
            from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

            settings.data_dir.mkdir(parents=True, exist_ok=True)
            return await stack.enter_async_context(AsyncSqliteSaver.from_conn_string(str(settings.data_dir / "threads.sqlite")))
        except Exception as exc:
            log.warning("SQLite checkpointer unavailable (%s); conversations will not survive restarts", exc)
    from langgraph.checkpoint.memory import InMemorySaver

    return InMemorySaver()


def register_agent(app: FastAPI, checkpointer) -> None:
    from ag_ui_langgraph import add_langgraph_fastapi_endpoint
    from copilotkit import LangGraphAGUIAgent

    graph = build_graph(checkpointer)
    app.state.graph = graph  # read by GET /api/threads/{id} (history restore)
    agent = LangGraphAGUIAgent(
        name=AGENT_NAME,
        description="PaperPilot: a supervisor with reader, citation, visual, summary, notes and podcast sub-agents.",
        graph=graph,
        emit_raw_events=False,  # keep events small; state carries the artifacts
    )
    add_langgraph_fastapi_endpoint(app, agent, "/agent")


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncExitStack() as stack:
        register_agent(app, await make_checkpointer(stack))
        s = get_settings()
        log.info("PaperPilot %s ready - model=%s%s", __version__, s.model, " (offline heuristics)" if s.offline else "")
        yield


app = FastAPI(title="PaperPilot API", version=__version__, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class PaperDetail(PaperSummary):
    references: list[Reference]
    arxiv_id: str | None = None
    doi: str | None = None


@app.get("/api/health")
def health():
    s = get_settings()
    return {"status": "ok", "version": __version__, "model": s.model, "offline": s.offline, "tts": s.tts_provider}


@app.get("/api/papers", response_model=list[PaperSummary])
def list_papers():
    return get_store().list()


@app.post("/api/papers", response_model=PaperSummary)
async def upload_paper(file: UploadFile = File(...)):
    data = await file.read()
    if not data.startswith(b"%PDF"):
        raise HTTPException(400, "Please upload a PDF file.")
    if len(data) > get_settings().max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"PDF is larger than {get_settings().max_upload_mb} MB.")
    try:
        paper = get_store().add(data, file.filename or "paper.pdf")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return PaperSummary.of(paper)


@app.get("/api/papers/{paper_id}", response_model=PaperDetail)
def get_paper(paper_id: str):
    try:
        p = get_store().get(paper_id)
    except PaperNotFound:
        raise HTTPException(404, "Paper not found") from None
    return PaperDetail(**PaperSummary.of(p).model_dump(), references=p.references, arxiv_id=p.arxiv_id, doi=p.doi)


@app.get("/api/papers/{paper_id}/pdf")
def get_pdf(paper_id: str):
    try:
        return FileResponse(get_store().pdf_path(paper_id), media_type="application/pdf")
    except PaperNotFound:
        raise HTTPException(404, "Paper not found") from None


ARTIFACT_KEYS = ("paper_id", "activity", "sources", "citations", "visuals", "summary", "notes", "podcast")


@app.get("/api/threads/{thread_id}")
async def get_thread(thread_id: str, request: Request):
    """A thread's saved conversation (AG-UI messages) and artifacts, from the LangGraph
    checkpointer. The browser uses it to restore a paper's chat after a reload, since the
    CopilotKit runtime only replays runs it still holds in memory."""
    from ag_ui_langgraph.utils import langchain_messages_to_agui

    graph = getattr(request.app.state, "graph", None)
    if graph is None:
        raise HTTPException(503, "Agent not ready")
    snapshot = await graph.aget_state({"configurable": {"thread_id": thread_id}})
    values = snapshot.values or {}
    messages = [
        m.model_dump(by_alias=True, exclude_none=True, mode="json")
        for m in langchain_messages_to_agui(values.get("messages") or [])
        if m.role in ("user", "assistant", "tool")  # streamed reasoning is not replayed
    ]
    return {"thread_id": thread_id, "messages": messages, "state": {k: values.get(k) for k in ARTIFACT_KEYS if values.get(k) is not None}}


class AudioRequest(BaseModel):
    segments: list[dict]


@app.post("/api/podcast/audio")
async def podcast_audio(req: AudioRequest):
    try:
        audio = await synthesize(req.segments)
    except TTSUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    return Response(audio, media_type="audio/mpeg", headers={"Content-Disposition": 'attachment; filename="paperpilot-episode.mp3"'})


class NotesExport(BaseModel):
    title: str = "PaperPilot notes"
    markdown: str


NOTES_CSS = """
body { font-family: sans-serif; font-size: 11pt; line-height: 1.45; color: #1a1a2e; }
h1 { font-size: 18pt; color: #3b2fc9; } h2 { font-size: 14pt; color: #3b2fc9; margin-top: 14pt; }
blockquote { color: #555; border-left: 3px solid #c7c2f5; padding-left: 8pt; font-style: italic; }
code { font-family: monospace; }
"""


@app.post("/api/notes/pdf")
def export_notes(req: NotesExport):
    html = f"<h1>{req.title}</h1>" + md.markdown(req.markdown, extensions=["extra", "sane_lists"])
    story = fitz.Story(html=html, user_css=NOTES_CSS)
    buf = fitz.io.BytesIO() if hasattr(fitz, "io") else __import__("io").BytesIO()
    writer = fitz.DocumentWriter(buf)
    rect, where = fitz.paper_rect("a4"), fitz.paper_rect("a4") + (54, 54, -54, -54)
    more = True
    while more:
        dev = writer.begin_page(rect)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()
    return Response(buf.getvalue(), media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="paperpilot-notes.pdf"'})
