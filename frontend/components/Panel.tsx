"use client";
// Workspace tabs other than Chat: every artifact kind, outside the chat history.
import { useState } from "react";
import { Note, PilotState, downloadBlob, exportNotesPdf } from "@/lib/api";
import { CitationList } from "./cards/CitationList";
import { Markdown } from "./cards/Markdown";
import { noteBody } from "./cards/NoteCard";
import { PodcastPlayer } from "./cards/PodcastPlayer";
import { SourcesList } from "./cards/SourcesCard";
import { SummaryCard } from "./cards/SummaryCard";
import { VisualCard } from "./cards/VisualCard";
import { PanelTab, useWorkspace } from "./workspace";

function Empty({ text, command, label }: { text: string; command?: string; label?: string }) {
  const ws = useWorkspace();
  return (
    <div className="empty">
      <p>{text}</p>
      {command && <button onClick={() => ws.send(command)} disabled={ws.running}>{label}</button>}
    </div>
  );
}

export function PanelView({ tab, state, paperTitle }: { tab: Exclude<PanelTab, "chat">; state: PilotState; paperTitle: string }) {
  switch (tab) {
    case "sources":
      return state.sources?.length ? (
        <section className="panel-section"><h2 className="panel-h">Sources for the latest answer</h2><SourcesList sources={state.sources} /></section>
      ) : <Empty text="Ask a question and the passages behind the answer appear here." />;
    case "citations":
      return state.citations ? (
        <section className="panel-section"><h2 className="panel-h">{state.citations.title}</h2><CitationList citations={state.citations} /></section>
      ) : <Empty text="No citation search yet." command="/cite Show the key references" label="Find the key references" />;
    case "visuals":
      return state.visuals?.length ? (
        <div className="panel-stack">
          {[...state.visuals].reverse().map((v) => (
            <section key={v.id} className="panel-section"><h2 className="panel-h">{v.title}</h2><VisualCard visual={v} /></section>
          ))}
        </div>
      ) : <Empty text="No visual explanations yet." command="/visualize Explain the core method" label="Diagram the method" />;
    case "summary":
      return state.summary ? (
        <section className="panel-section"><h2 className="panel-h">{state.summary.scope === "paper" ? "Paper summary" : "Summary of your selection"}</h2><SummaryCard summary={state.summary} /></section>
      ) : <Empty text="No summary yet." command="/summarize Summarize the whole paper" label="Summarize the paper" />;
    case "podcast":
      return state.podcast ? (
        <section className="panel-section"><h2 className="panel-h">{state.podcast.title}</h2><PodcastPlayer podcast={state.podcast} /></section>
      ) : <Empty text="No episode yet." command="/podcast Make a podcast episode" label="Record an episode" />;
    case "notes":
      return <Notebook notes={state.notes || []} paperTitle={paperTitle} />;
  }
}

function Notebook({ notes, paperTitle }: { notes: Note[]; paperTitle: string }) {
  const ws = useWorkspace();
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!notes.length) {
    return <Empty text="Select a passage in the PDF and choose Magic Select: the notes collect here, ready to edit and export." />;
  }

  const all = notes.map((n) => n.markdown).join("\n\n---\n\n");
  const save = (id: string) => {
    ws.updateState({ notes: notes.map((n) => (n.id === id ? { ...n, markdown: draft, title: draft.match(/^##\s+(.+)$/m)?.[1] || n.title } : n)) });
    setEditing(null);
  };
  const remove = (id: string) => ws.updateState({ notes: notes.filter((n) => n.id !== id) });
  const exportPdf = async () => {
    setBusy(true);
    setError(null);
    try {
      downloadBlob(await exportNotesPdf(`Notes: ${paperTitle}`, all), "paperpilot-notes.pdf");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="notebook">
      <div className="notebook-bar">
        <span className="muted small">{notes.length} note{notes.length === 1 ? "" : "s"} · edits are kept with this paper</span>
        <span className="grow" />
        <button onClick={() => downloadBlob(new Blob([`# Notes: ${paperTitle}\n\n${all}\n`], { type: "text/markdown" }), "paperpilot-notes.md")}>Export .md</button>
        <button className="primary" onClick={exportPdf} disabled={busy}>{busy ? "Exporting…" : "Export PDF"}</button>
      </div>
      {error && <p className="error-text small">{error}</p>}
      {notes.map((n) => (
        <article key={n.id} className="nb-note">
          <header>
            <h3>{n.title}</h3>
            {n.page ? <button className="link" onClick={() => ws.goToPage(n.page!)}>p.{n.page}</button> : null}
            <span className="grow" />
            {editing === n.id ? (
              <>
                <button className="ghost" onClick={() => setEditing(null)}>Cancel</button>
                <button className="primary" onClick={() => save(n.id)}>Save</button>
              </>
            ) : (
              <>
                <button className="ghost" onClick={() => { setEditing(n.id); setDraft(n.markdown); }}>Edit</button>
                <button className="ghost" onClick={() => remove(n.id)} title="Remove this note">Remove</button>
              </>
            )}
          </header>
          {editing === n.id ? (
            <textarea className="nb-editor" value={draft} onChange={(e) => setDraft(e.target.value)} rows={Math.min(24, draft.split("\n").length + 2)} autoFocus />
          ) : (
            <Markdown content={noteBody(n.markdown)} className="note-md" />
          )}
        </article>
      ))}
    </div>
  );
}
