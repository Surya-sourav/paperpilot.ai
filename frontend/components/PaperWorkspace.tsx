"use client";
// The paper workspace: PDF (left), agent chat + quick actions (right), live agent
// activity in the header. Selections in the PDF become `selection`/`current_page`
// in the agent's shared state before every run.
import { CopilotChat, useAgent, useCopilotKit } from "@copilotkit/react-core/v2";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AGENT_ID, PaperSummary, PilotState, getThread, pdfUrl } from "@/lib/api";
import { ActivityStrip } from "./ActivityStrip";
import { ArtifactRenderer } from "./ArtifactCard";
import { ChatMarkdown } from "./cards/Markdown";
import { PanelView } from "./Panel";
import type { PdfViewerHandle, SelectionInfo } from "./PdfViewer";
import { ThemeToggle } from "./ThemeToggle";
import { PanelTab, Workspace, WorkspaceContext } from "./workspace";

const PdfViewer = dynamic(() => import("./PdfViewer"), {
  ssr: false,
  loading: () => (
    <div className="pdf-status">
      <span className="spinner" /> Loading viewer…
    </div>
  ),
});

const QUICK_ACTIONS: { label: string; command: string }[] = [
  { label: "Summarize", command: "/summarize Summarize the whole paper" },
  { label: "Diagram the method", command: "/visualize Explain the core method" },
  { label: "Key references", command: "/cite Show the key references" },
  { label: "Related work", command: "/cite Find related papers" },
  { label: "Podcast", command: "/podcast Make a podcast episode" },
];

const TABS: { id: PanelTab; label: string; count?: (s: PilotState) => number }[] = [
  { id: "chat", label: "Chat" },
  { id: "sources", label: "Sources", count: (s) => s.sources?.length || 0 },
  { id: "citations", label: "Citations", count: (s) => s.citations?.items.length || 0 },
  { id: "visuals", label: "Visuals", count: (s) => s.visuals?.length || 0 },
  { id: "summary", label: "Summary", count: (s) => (s.summary ? 1 : 0) },
  { id: "notes", label: "Notes", count: (s) => s.notes?.length || 0 },
  { id: "podcast", label: "Podcast", count: (s) => (s.podcast ? 1 : 0) },
];

export function PaperWorkspace({ paper, onClose }: { paper: PaperSummary; onClose: () => void }) {
  const { agent } = useAgent({ agentId: AGENT_ID });
  const { copilotkit } = useCopilotKit();
  const state = (agent.state || {}) as PilotState;
  const running = agent.isRunning;

  const viewer = useRef<PdfViewerHandle>(null);
  const [selection, setSelection] = useState<SelectionInfo | null>(null);
  const selectionRef = useRef<SelectionInfo | null>(null);
  selectionRef.current = selection;
  const pageRef = useRef(1);
  const [tab, setTab] = useState<PanelTab>("chat");
  const [error, setError] = useState<string | null>(null);

  // A fresh shared state for this paper, then restore its saved thread (conversation +
  // artifacts) from the backend checkpointer if the chat runtime had nothing to replay.
  useEffect(() => {
    agent.setState({ paper_id: paper.id, selection: null, current_page: 1 });
    let cancelled = false;
    const restore = async () => {
      const saved = await getThread(paper.id);
      if (cancelled || !saved || !saved.messages.length) return;
      await new Promise((r) => setTimeout(r, 600)); // let the chat's own connect/replay land first
      if (cancelled || agent.isRunning || agent.messages.length > 0) return;
      agent.setMessages(saved.messages);
      agent.setState({ ...saved.state, paper_id: paper.id, selection: null, current_page: 1 });
    };
    restore();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [paper.id]);

  const pushContext = useCallback(() => {
    const sel = selectionRef.current;
    agent.setState({
      ...((agent.state || {}) as PilotState),
      paper_id: paper.id,
      selection: sel?.text ?? null,
      current_page: sel?.page ?? pageRef.current,
    });
  }, [agent, paper.id]);

  // Messages typed into the chat run with whatever is in agent.state, so keep it current.
  useEffect(() => {
    pushContext();
  }, [selection, pushContext]);

  const send = useCallback(
    async (text: string) => {
      if (agent.isRunning) return;
      setError(null);
      pushContext();
      setTab("chat");
      agent.addMessage({ id: crypto.randomUUID(), role: "user", content: text });
      try {
        await copilotkit.runAgent({ agent });
      } catch (e) {
        setError((e as Error).message || "The agent run failed.");
      }
    },
    [agent, copilotkit, pushContext],
  );

  const workspace: Workspace = useMemo(
    () => ({
      paperId: paper.id,
      goToPage: (n) => viewer.current?.goToPage(n),
      highlight: (text, page) => viewer.current?.highlight(text, page),
      send,
      openTab: setTab,
      updateState: (patch) => agent.setState({ ...((agent.state || {}) as PilotState), ...patch }),
      running,
    }),
    [paper.id, send, agent, running],
  );

  // "/" focuses the chat input (unless typing somewhere already).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (e.key !== "/" || !t || t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable) return;
      const box = document.querySelector<HTMLTextAreaElement>(".agent-pane textarea");
      if (box) {
        e.preventDefault();
        box.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const onSelection = useCallback((sel: SelectionInfo) => setSelection(sel), []);
  const onPageChange = useCallback((p: number) => {
    pageRef.current = p;
  }, []);

  return (
    <WorkspaceContext.Provider value={workspace}>
      <ArtifactRenderer />
      <div className="app-shell">
        <header className="topbar">
          <button className="ghost back" onClick={onClose} title="Back to library">← Library</button>
          <div className="topbar-title" title={paper.title}>
            <span className="wordmark">PaperPilot</span>
            <span className="paper-name truncate">{paper.title}</span>
          </div>
          <ActivityStrip activity={state.activity || []} running={running} />
          <ThemeToggle />
        </header>

        <main className="workspace">
          <section className="pdf-pane">
            <PdfViewer
              url={pdfUrl(paper.id)}
              handle={viewer}
              onSelection={onSelection}
              onCommand={send}
              onPageChange={onPageChange}
            />
          </section>

          <section className="agent-pane">
            <nav className="tabs" role="tablist">
              {TABS.map((t) => {
                const n = t.count?.(state) ?? 0;
                return (
                  <button key={t.id} role="tab" aria-selected={tab === t.id} className={tab === t.id ? "on" : ""} onClick={() => setTab(t.id)}>
                    {t.label}
                    {n > 0 && <span className="tab-count">{n}</span>}
                  </button>
                );
              })}
            </nav>
            {tab !== "chat" && (
              <div className="panel">
                <PanelView tab={tab} state={state} paperTitle={paper.title} />
              </div>
            )}
            <div className="chat-wrap" hidden={tab !== "chat"}>
            <div className="quick-actions">
              {QUICK_ACTIONS.map((a) => (
                <button key={a.label} className="pill" disabled={running} onClick={() => send(a.command)}>
                  {a.label}
                </button>
              ))}
            </div>

            {selection && (
              <div className="selection-chip">
                <span className="sel-label">Selection · p.{selection.page}</span>
                <span className="sel-text">“{selection.text.slice(0, 140)}{selection.text.length > 140 ? "…" : ""}”</span>
                <span className="sel-actions">
                  <button className="link" disabled={running} onClick={() => send("/notes")}>Make notes</button>
                  <button className="link" onClick={() => setSelection(null)} aria-label="Clear selection" title="Clear selection">✕</button>
                </span>
              </div>
            )}
            {error && (
              <div className="banner error" role="alert">
                {error}
                <button className="link" onClick={() => setError(null)}>Dismiss</button>
              </div>
            )}

            <CopilotChat
              agentId={AGENT_ID}
              threadId={paper.id}
              className="chat"
              labels={{ chatInputPlaceholder: selection ? "Ask about your selection…  ( / to focus )" : "Ask anything about this paper…  ( / to focus )" }}
              messageView={{ assistantMessage: { markdownRenderer: ChatMarkdown, toolbarVisible: false } }}
            />
            </div>
          </section>
        </main>
      </div>
    </WorkspaceContext.Provider>
  );
}
