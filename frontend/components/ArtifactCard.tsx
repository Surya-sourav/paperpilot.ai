"use client";
// Renders the backend's synthetic `show_artifact` tool calls as cards in the chat.
// The card reads the artifact from shared agent state by kind/id.
// TODO(CLAUDE.md, task 3): replace these plain cards with the rich components
// (Mermaid diagram, Recharts chart, citation list, audio player, ...).
import { useAgent, useRenderTool } from "@copilotkit/react-core/v2";
import { z } from "zod";
import { AGENT_ID, PilotState } from "@/lib/api";

const params = z.object({ kind: z.string(), id: z.string(), title: z.string().optional() });

function Card({ kind, id, title }: z.infer<typeof params>) {
  const { agent } = useAgent({ agentId: AGENT_ID });
  const s = (agent.state || {}) as PilotState;
  let body: React.ReactNode = null;
  if (kind === "sources") {
    body = (s.sources || []).map((x) => (
      <li key={x.id}><b>[{x.tag}] p.{x.page}</b> · {x.section}: {x.snippet.slice(0, 160)}…</li>
    ));
  } else if (kind === "citations" && s.citations?.id === id) {
    body = s.citations.items.slice(0, 8).map((w) => (
      <li key={w.id}>
        {w.verified ? "✅" : "❔"} {w.url ? <a href={w.url} target="_blank" rel="noreferrer">{w.title}</a> : w.title} ({w.year ?? "n.d."}) · {w.source}
      </li>
    ));
  } else if (kind === "visual") {
    const v = (s.visuals || []).find((x) => x.id === id);
    body = v ? <pre className="mermaid-src">{v.mermaid}</pre> : null;
  } else if (kind === "summary" && s.summary?.id === id) {
    body = <li>{s.summary.tldr}</li>;
  } else if (kind === "note") {
    const n = (s.notes || []).find((x) => x.id === id);
    body = n ? <pre>{n.markdown}</pre> : null;
  } else if (kind === "podcast" && s.podcast?.id === id) {
    body = <li>{s.podcast.segments.length} segments · ~{s.podcast.minutes} min</li>;
  }
  return (
    <div className="artifact-card">
      <div className="artifact-kind">{kind}</div>
      <div className="artifact-title">{title}</div>
      <ul>{body}</ul>
    </div>
  );
}

export function ArtifactRenderer() {
  useRenderTool(
    {
      name: "show_artifact",
      parameters: params,
      render: ({ parameters, status }) =>
        status === "inProgress" ? <div className="artifact-card">Preparing…</div> : <Card {...(parameters as z.infer<typeof params>)} />,
    },
    [],
  );
  return null;
}
