# CLAUDE.md: PaperPilot v2 build spec

You are continuing PaperPilot v2. Read `README.md` first for the architecture. **The backend is complete and tested; most remaining work is the frontend.** Work through the tasks below in order. After each task: run the checks, then commit with a clear message.

## Ground rules

- **Backend contract is fixed.** Don't rename state keys, artifact shapes, the `show_artifact` tool, REST routes or the agent name `paperpilot` without updating both sides and the tests. The shapes are typed in `frontend/lib/api.ts` (mirror of `backend/paperpilot/agents/state.py` and the agents' artifact dicts).
- **Checks before every commit**
  - Backend: `cd backend && pytest` (all green, offline).
  - Frontend: `cd frontend && npm run typecheck && npm run build`.
- **CopilotKit v2 only.** Import from `@copilotkit/react-core/v2` (the v1 root exports are deprecated). Hooks in use: `useAgent` (shared state via `agent.state` / `agent.setState`), `useRenderTool` (chat cards), `useCopilotKit().copilotkit.runAgent({ agent })`. If an API is unclear, read the package's `.d.mts` types in `node_modules/@copilotkit/react-core/dist/` rather than guessing.
- Browser-only libraries (pdf.js, mermaid) must be loaded client-side (`"use client"` + `next/dynamic` with `ssr: false` where needed).
- All REST calls go through the same-origin proxy `"/api/backend/..."` (see `lib/api.ts`), never directly to the backend URL.
- Keep the app usable in **offline mode** (`PAPERPILOT_MODEL=offline`): every artifact is produced, just with extractive content.

## How the pieces talk

- Chat + agent runs: `CopilotChat` → `/api/copilotkit` (CopilotKit runtime, `app/api/copilotkit/[[...slug]]/route.ts`) → `BACKEND_URL/agent` (AG-UI).
- Thread per paper: `threadId = paper.id`, so each paper has its own memory.
- UI → agent: `agent.setState({ paper_id, selection, current_page })` before a run.
- Quick actions send slash commands as user messages: `/summarize`, `/cite`, `/visualize`, `/notes`, `/podcast`, `/ask` (see `backend/paperpilot/agents/supervisor.py: COMMANDS`).
- Agent → UI: artifacts in `agent.state` (`sources`, `citations`, `visuals[]`, `summary`, `notes[]`, `podcast`, `activity[]`) + `show_artifact {kind, id, title}` tool calls rendered in the chat by `components/ArtifactCard.tsx`.

## Tasks

### 1. Real PDF viewer with selection capture
Replace the `<iframe>` + textarea in `app/page.tsx`.
- Use `react-pdf` (pdf.js) with the text layer enabled; continuous scroll; zoom; page indicator.
- On text selection inside a page: set `selection` (trimmed, max ~4000 chars) and `current_page`, push them to the agent with `agent.setState`. Show a floating toolbar near the selection with **Ask**, **Explain visually**, **Magic Select (notes)**, **Find cited works**, **Summarize selection** (sends `/ask …`, `/visualize …`, `/notes`, `/cite`, `/summarize Summarize the selected passage`).
- Expose `goToPage(n)` and `highlight(text)` (best-effort match of a snippet's first ~12 words in the text layer).
- **Done when:** selecting text in the PDF and clicking Magic Select produces a note card without typing anything.

### 2. Workspace side panel
Add a tabbed panel (Chat | Sources | Citations | Visuals | Summary | Notes | Podcast) or a collapsible drawer, reading from `agent.state`.
- Sources: list `[S#] p.N · section · snippet`; click → `goToPage` + highlight.
- Citations: list with verified badge (✅ verified / ❔ unresolved), year, venue, citation count, "influential" badge, `why` line, relation tag, links (`url`, `pdf_url`), plus `notes` (provider fallback messages) in muted text. Filters: verified only, sort by year/citations.
- **Done when:** every artifact kind is viewable outside the chat history.

### 3. Rich generative-UI cards (the "visual effects")
Upgrade `components/ArtifactCard.tsx`; reuse the same components in the panel.
- **Visual**: render `mermaid` with the `mermaid` package (client-only, `securityLevel: "strict"`, show source + error if parsing fails); concept cards that animate in (stagger, e.g. `framer-motion`/`motion`), optional analogy on flip/hover; `steps` as an interactive stepper (next/prev, progress); `chart` with `recharts` (grouped bars per series; line when `kind === "line"`).
- **Summary**: TL;DR hero line, contributions, method, results, limitations, collapsible per-section summaries with page links.
- **Podcast**: script with speaker avatars (Maya / Dr. Rao); "Generate audio" → `POST /api/backend/podcast/audio` with `{segments}` → `<audio>` player + download. Handle 503 (TTS unavailable) with a friendly message.
- **Note**: rendered markdown + "Open in notebook".
- Render assistant markdown properly and turn `[S1]`-style tags into clickable chips that jump to the page.
- **Done when:** each of the six agents produces a card that looks finished, in light and dark mode.

### 4. Notebook (v1 "Notes" tab parity)
- Editor (TipTap or a markdown editor) prefilled with all `notes[].markdown`; user edits are kept in `agent.setState({ notes })` (keep each note's `id`).
- Buttons: **Export PDF** (`POST /api/backend/notes/pdf` `{title, markdown}` → download), **Export .md**.
- **Done when:** a note made via Magic Select can be edited and exported as a PDF.

### 5. Agent activity & plan visibility
- Header strip showing the supervisor's plan and each agent's live status from `state.activity` (running = animated, done = check), with the agent's label and detail.
- **Done when:** a multi-step request ("summarize this and diagram the method") visibly shows both agents running in order.

### 6. Library & threads
- Landing page lists uploaded papers (`GET /api/backend/papers`) with title, pages, references count; upload with drag-and-drop and progress; open a paper → `threadId = paper.id` so earlier chat history reloads.
- History reload uses the LangGraph checkpointer (thread = paper id). If you also want CopilotKit's thread list endpoints, configure `identifyUser` (or `threads: { access: "open" }` for single-user demos) on `CopilotRuntime` in `app/api/copilotkit/[[...slug]]/route.ts`; until then `GET /threads` returns 403 (harmless).
- **Done when:** reloading the browser and reopening a paper shows the previous conversation.

### 7. Polish & deploy
- Responsive layout (stack panes on narrow screens), keyboard shortcuts (`/` focus chat, `[`/`]` pages), empty/loading/error states, favicon + meta.
- Verify `docker compose up --build` works, then deploy with `render.yaml` (see README). Smoke-test on Render: upload, ask, `/cite`, `/visualize`, `/podcast` (audio), notes PDF export.

### Optional backend follow-ups (only after 1-7)
- Extract figures/tables from the PDF (`pymupdf` images + captions) and let the Visual Explainer reference them.
- OCR fallback for scanned PDFs.
- Postgres checkpointer + object storage for papers (multi-instance deploys).
- Auth + per-user libraries; rate limiting on `/agent`.
- Cache Semantic Scholar responses per paper.

## Useful commands

```bash
cd backend && source .venv/bin/activate && uvicorn paperpilot.server:app --reload --port 8000
cd frontend && npm run dev
python backend/tests/make_sample_pdf.py sample.pdf     # demo PDF with citations and results
curl localhost:8000/api/health
```
