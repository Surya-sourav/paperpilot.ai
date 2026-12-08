"use client";
// Skeleton UI: library + upload, PDF on the left, agent chat on the right,
// agent activity strip, and quick-action buttons that send slash commands.
// See CLAUDE.md for the full UI to build on top of this.
import { CopilotChat, useAgent, useCopilotKit } from "@copilotkit/react-core/v2";
import { useCallback, useEffect, useState } from "react";
import { ArtifactRenderer } from "@/components/ArtifactCard";
import { AGENT_ID, API, PaperSummary, PilotState, listPapers, uploadPaper } from "@/lib/api";

const ACTIONS: { label: string; command: string; needsSelection?: boolean }[] = [
  { label: "Summarize", command: "/summarize Summarize the whole paper" },
  { label: "Key references", command: "/cite Show the key references" },
  { label: "Related work", command: "/cite Find related papers" },
  { label: "Explain visually", command: "/visualize Explain the core method" },
  { label: "Podcast", command: "/podcast Make a podcast episode" },
  { label: "Magic Select → notes", command: "/notes", needsSelection: true },
  { label: "What do these citations refer to?", command: "/cite", needsSelection: true },
];

export default function Home() {
  const { agent } = useAgent({ agentId: AGENT_ID });
  const { copilotkit } = useCopilotKit();
  const state = (agent.state || {}) as PilotState;
  const [papers, setPapers] = useState<PaperSummary[]>([]);
  const [paper, setPaper] = useState<PaperSummary | null>(null);
  const [selection, setSelection] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listPapers().then(setPapers);
  }, []);

  // Keep the agent's shared state in sync with what the user is looking at.
  useEffect(() => {
    if (paper) agent.setState({ ...(agent.state || {}), paper_id: paper.id, selection: selection || null });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [paper?.id, selection]);

  const onUpload = async (file?: File) => {
    if (!file) return;
    setError(null);
    try {
      const p = await uploadPaper(file);
      setPaper(p);
      setPapers((ps) => [p, ...ps.filter((x) => x.id !== p.id)]);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const send = useCallback(
    async (text: string) => {
      agent.addMessage({ id: crypto.randomUUID(), role: "user", content: text });
      await copilotkit.runAgent({ agent });
    },
    [agent, copilotkit],
  );

  if (!paper) {
    return (
      <main className="landing">
        <h1>PaperPilot</h1>
        <p>Upload a research paper and work through it with a team of agents.</p>
        <label className="upload">
          Upload PDF
          <input type="file" accept="application/pdf" hidden onChange={(e) => onUpload(e.target.files?.[0])} />
        </label>
        {error && <p className="error">{error}</p>}
        {papers.length > 0 && (
          <ul className="library">
            {papers.map((p) => (
              <li key={p.id}><button onClick={() => setPaper(p)}>{p.title}</button></li>
            ))}
          </ul>
        )}
      </main>
    );
  }

  return (
    <main className="workspace">
      <ArtifactRenderer />
      <section className="pdf-pane">
        <header>
          <button onClick={() => setPaper(null)}>← Library</button>
          <strong>{paper.title}</strong>
        </header>
        {/* TODO(CLAUDE.md, task 1): replace with react-pdf + text layer so selections are captured automatically. */}
        <iframe src={`${API}/papers/${paper.id}/pdf`} title="paper" />
        <textarea
          placeholder="Paste or type a passage here to use Magic Select / citation lookup…"
          value={selection}
          onChange={(e) => setSelection(e.target.value)}
        />
      </section>
      <section className="agent-pane">
        <div className="activity">
          {(state.activity || []).map((a) => (
            <span key={a.agent} className={`chip ${a.status}`}>{a.label}: {a.detail}</span>
          ))}
        </div>
        <div className="actions">
          {ACTIONS.map((a) => (
            <button key={a.label} disabled={a.needsSelection && !selection} onClick={() => send(a.command)}>
              {a.label}
            </button>
          ))}
        </div>
        <CopilotChat agentId={AGENT_ID} threadId={paper.id} className="chat" />
      </section>
    </main>
  );
}
