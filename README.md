# PaperPilot v2

**Read research papers with a team of AI agents.** Upload a PDF and PaperPilot answers questions with page-cited evidence, finds the real works it cites (and the ones citing it), explains methods with diagrams and charts, summarizes it, turns highlighted passages into study notes, and records a two-host podcast about it.

v2 is a ground-up rebuild of the original single-file Flask app (kept in [`legacy/`](legacy/)) on a **LangGraph multi-agent architecture** with an **agentic UI** (CopilotKit over the AG-UI protocol).

| | v1 (legacy) | v2 |
|---|---|---|
| Q&A | First 2,000 characters of the paper only, no memory | Retrieval over the **whole** paper, answers cite `[S1]` passages with page numbers, per-paper conversation memory |
| Citations | – | **Citation Scout**: resolves `[12]` / `(Smith et al., 2020)` in a selection to the actual works; key references, cited-by, related work, topic search. Semantic Scholar → Crossref → arXiv, every result verified with a link |
| Visual explanations | – | **Visual Explainer**: Mermaid diagram, concept cards, step-by-step walkthrough, charts built from the paper's own numbers |
| Summaries | Sequential chunk calls from the browser | Parallel map-reduce over sections (LangGraph `Send`), structured digest |
| Magic Select | Selection → notes | Selection → structured study notes (definitions, key points, questions), notebook export to PDF |
| Podcast | Narration + gTTS | Two-host script (host + expert), two voices, gTTS or OpenAI TTS |
| Model | Cerebras llama3.1-8b, hard-coded | Any LangChain provider via one env var, or **offline mode** with no key |

## Architecture

```mermaid
flowchart LR
  UI["Next.js + CopilotKit v2<br/>(chat, PDF, artifact cards)"] -- AG-UI over SSE --> RT["/api/copilotkit<br/>CopilotKit runtime"]
  RT --> API["FastAPI /agent<br/>(ag-ui-langgraph)"]
  UI -- REST via /api/backend proxy --> REST["FastAPI /api/*<br/>upload · pdf · audio · notes"]
  API --> G
  subgraph G["LangGraph"]
    S["supervisor<br/>(plans 1-3 steps)"] --> D{"dispatch"}
    D --> R["Paper Reader"]
    D --> C["Citation Scout"]
    D --> V["Visual Explainer"]
    D --> M["Summarizer<br/>(map-reduce subgraph)"]
    D --> N["Note Taker"]
    D --> P["Podcaster"]
    R & C & V & M & N & P --> D
  end
  C --> EXT["Semantic Scholar · Crossref · arXiv"]
  G --- CK[("SQLite checkpointer<br/>per-paper threads")]
```

- **Supervisor** turns each message into a plan (slash commands from UI buttons route deterministically; free text is planned by the model). Plans can chain agents: *"summarize this and diagram the method"* → Summarizer → Visual Explainer.
- **Shared state is the UI state.** Agents write artifacts (`sources`, `citations`, `visuals`, `summary`, `notes`, `podcast`, `activity`) into graph state, which AG-UI streams to the browser. The browser writes `paper_id`, `selection` and `current_page`.
- **Generative UI**: each agent ends with a synthetic `show_artifact` tool call; the frontend renders it as a rich card in the chat.
- **Provider-agnostic, failure-tolerant LLM layer** (`paperpilot/llm.py`): every model call has a deterministic fallback, so the app works with no API key (offline mode) and degrades gracefully when a provider errors.
- **No invented citations**: candidate works only come from scholarly APIs; the model may only rank/annotate IDs it was given.

## Quick start (local)

Requirements: Python 3.11+, Node 20+ (or just Docker).

```bash
# 1. Backend
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev,anthropic]"                       # pick the extra(s) for your provider
cp .env.example .env                                    # set PAPERPILOT_MODEL + key, or leave "offline"
uvicorn paperpilot.server:app --reload --port 8000

# 2. Frontend (new terminal)
cd frontend
cp .env.example .env.local                              # BACKEND_URL=http://localhost:8000
npm install
npm run dev                                             # http://localhost:3000
```

Or both at once: `docker compose up --build` → http://localhost:3000.

Run the tests: `cd backend && pytest` (offline, no network needed; scholarly APIs are mocked).

## Configuration (backend `.env`)

| Variable | Default | Purpose |
|---|---|---|
| `PAPERPILOT_MODEL` | `offline` | `provider:model` for LangChain `init_chat_model`, e.g. `anthropic:claude-sonnet-4-5`, `openai:gpt-4.1`, `google_genai:gemini-2.5-pro`, `groq:openai/gpt-oss-120b`, `ollama:qwen3:14b` |
| `PAPERPILOT_FAST_MODEL` | = model | Cheaper model for routing and per-section summaries |
| `PAPERPILOT_EMBEDDINGS` | unset | e.g. `openai:text-embedding-3-small` to add dense retrieval to BM25 |
| `<PROVIDER>_API_KEY` | – | The key for the provider you chose |
| `SEMANTIC_SCHOLAR_API_KEY` | unset | Optional; without it requests use the shared (throttled) pool and fall back to Crossref/arXiv |
| `PAPERPILOT_CONTACT_EMAIL` | unset | Optional; Crossref's faster "polite pool" |
| `PAPERPILOT_TTS_PROVIDER` | `gtts` | `gtts`, `openai` or `none` |
| `PAPERPILOT_DATA_DIR` | `./data` | Uploaded papers + `threads.sqlite` conversation memory |
| `PAPERPILOT_CORS_ORIGINS` | `["http://localhost:3000"]` | JSON list of allowed browser origins |

Also: `PAPERPILOT_MAX_RETRIES` (default 3) and `PAPERPILOT_SUMMARY_CONCURRENCY` (default 3).

Frontend: only `BACKEND_URL` (read at runtime by the Next.js API routes).

## Deploy to Render (one Blueprint, two services)

[`render.yaml`](render.yaml) creates two Docker web services from this repo: **paperpilot-api** (FastAPI, `rootDir: backend`) and **paperpilot-web** (Next.js, `rootDir: frontend`). The browser only talks to the web service, which proxies REST and agent traffic to the API server-side.

1. Make sure `main` is pushed (`git push origin main`).
2. Render dashboard → **New → Blueprint** → connect the GitHub repo → branch **`main`** → Render reads `render.yaml`.
3. Fill in the prompted values (below) → **Apply**. Both images build (~5–8 min the first time).
4. Open the **paperpilot-api** service and copy its public URL (e.g. `https://paperpilot-api.onrender.com`; Render may add a suffix). Check `https://<api-url>/api/health` returns `"offline": false`.
5. On **paperpilot-web → Environment**, set `BACKEND_URL` to that URL (no trailing slash) → **Save, rebuild and deploy** (it is read at runtime, so a plain restart is enough when only the URL changes).
6. Open the web URL and smoke-test: upload a PDF, ask a question, `/cite`, **Diagram the method**, **Podcast** → *Generate audio*, Magic Select → Notes → *Export PDF*.

### Environment variables on Render

**paperpilot-api**

| Variable | Value | Notes |
|---|---|---|
| `PAPERPILOT_MODEL` | `groq:openai/gpt-oss-120b` | Preset by the Blueprint. `offline` runs with no key. |
| `PAPERPILOT_FAST_MODEL` | `groq:openai/gpt-oss-20b` | Preset. Routing, citation triage, per-section summaries. |
| `GROQ_API_KEY` | your Groq key | **Required** (prompted). Without it every call falls back to offline heuristics. |
| `PAPERPILOT_CORS_ORIGINS` | `["https://paperpilot-web.onrender.com"]` | JSON list; set it to your actual web URL if Render gave it a suffix. |
| `SEMANTIC_SCHOLAR_API_KEY` | optional | Without it Semantic Scholar is throttled and Crossref/arXiv take over. |
| `PAPERPILOT_CONTACT_EMAIL` | optional | Crossref's faster "polite pool". |

`PAPERPILOT_DATA_DIR=/data` and `PORT` are set by the Dockerfile / Render.

**paperpilot-web**

| Variable | Value |
|---|---|
| `BACKEND_URL` | the API's public URL, e.g. `https://paperpilot-api.onrender.com` |

Free-plan notes: services sleep after ~15 min idle (the first request then takes ~1 min while both wake up, so open the API health URL first before a demo), and storage is ephemeral: uploaded papers and chat memory reset on every deploy/restart. For persistence, move the API to a paid plan and uncomment the `disk` block in `render.yaml`.

Groq free tier: ~30 requests/min and a few thousand tokens/min on `gpt-oss-120b`. Calls retry with backoff (`PAPERPILOT_MAX_RETRIES`, default 3) and the summarizer's map step is capped at 3 parallel calls (`PAPERPILOT_SUMMARY_CONCURRENCY`). If a call still fails, that step quietly uses its offline fallback; look for `using fallback` in the API logs.

## Known issues

- **Threads from before the reasoning fix**: chats created while Groq's streamed reasoning was enabled replay an unclosed reasoning message on reload, which logs `Cannot send 'RUN_FINISHED' while reasoning messages are still active` in the browser console. New threads are not affected; re-uploading a different paper (or clearing `data/threads.sqlite` locally) starts clean.
- **Source chips in older answers** point to the *latest* answer's sources (the backend keeps one `sources` list per thread), so `[S2]` in an earlier reply may jump to a different passage.
- **History reload** comes from the API's LangGraph checkpointer (`GET /api/threads/{paper_id}`), so it survives a restart of the web service but not of the API on Render's free plan (ephemeral disk).
- **Single-instance storage**: papers and threads live on the API's local disk (SQLite checkpointer), so run one API instance; see the optional follow-ups in `CLAUDE.md` for Postgres/object storage.
- **Scanned PDFs** without a text layer can't be selected or searched (no OCR yet).
- `docker compose up --build` was not re-verified locally in the last pass (Docker Desktop was paused); both Dockerfiles are unchanged apart from dependencies.

## Project layout

```
backend/
  paperpilot/
    config.py            settings (env vars)
    llm.py               provider-agnostic model calls + offline fallbacks
    ingest/              PDF parsing, sections, chunks, bibliography, citation-marker resolution
    retrieval.py         BM25 (+ optional embeddings) hybrid search
    integrations/scholar.py  Semantic Scholar, Crossref, arXiv clients + fallback chain
    agents/              supervisor, reader, citations, visual, summarizer, notes, podcast, graph
    server.py            FastAPI: REST + AG-UI endpoint (/agent)
    tts.py               podcast audio
  tests/                 offline end-to-end tests (pytest)
frontend/                Next.js 16 + CopilotKit v2 (skeleton; see CLAUDE.md)
legacy/                  v1 Flask app, unchanged
render.yaml              Render Blueprint
docker-compose.yml       local run of both services
CLAUDE.md                build spec / task list for Claude Code
```

## Roadmap

Done: backend + tests; PDF viewer with selection toolbar and page-jump/highlight; rich cards (Mermaid, concept cards, stepper, charts, summary, citations, podcast player, notes); workspace tabs and notebook with PDF/.md export; live plan/activity strip; library with drag-and-drop; per-paper history reload; light/dark themes. Remaining polish is tracked in [`CLAUDE.md`](CLAUDE.md).
