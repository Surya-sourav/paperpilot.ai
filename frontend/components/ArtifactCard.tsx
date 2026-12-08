"use client";
// Renders the backend's synthetic `show_artifact {kind, id, title}` tool calls as rich
// cards in the chat. Each card reads its artifact from shared agent state by kind/id;
// the same components are reused by the workspace panel.
import { useAgent, useRenderTool } from "@copilotkit/react-core/v2";
import { motion } from "motion/react";
import { z } from "zod";
import { AGENT_ID, PilotState } from "@/lib/api";
import { CitationList } from "./cards/CitationList";
import { NoteCard } from "./cards/NoteCard";
import { PodcastPlayer } from "./cards/PodcastPlayer";
import { SourcesList } from "./cards/SourcesCard";
import { SummaryCard } from "./cards/SummaryCard";
import { VisualCard } from "./cards/VisualCard";
import { PanelTab, useWorkspace } from "./workspace";

const params = z.object({ kind: z.string(), id: z.string(), title: z.string().optional() });
type Params = z.infer<typeof params>;

export const KIND: Record<string, { label: string; tab: PanelTab }> = {
  sources: { label: "Sources", tab: "sources" },
  citations: { label: "Citation Scout", tab: "citations" },
  visual: { label: "Visual explanation", tab: "visuals" },
  summary: { label: "Summary", tab: "summary" },
  note: { label: "Study note", tab: "notes" },
  podcast: { label: "Podcast episode", tab: "podcast" },
};

function Body({ kind, id, state }: { kind: string; id: string; state: PilotState }) {
  switch (kind) {
    case "sources":
      return state.sources?.length ? <SourcesList sources={state.sources} /> : null;
    case "citations":
      return state.citations?.id === id ? <CitationList citations={state.citations} compact /> : null;
    case "visual": {
      const v = state.visuals?.find((x) => x.id === id);
      return v ? <VisualCard visual={v} /> : null;
    }
    case "summary":
      return state.summary?.id === id ? <SummaryCard summary={state.summary} /> : null;
    case "note": {
      const n = state.notes?.find((x) => x.id === id);
      return n ? <NoteCard note={n} /> : null;
    }
    case "podcast":
      return state.podcast?.id === id ? <PodcastPlayer podcast={state.podcast} /> : null;
    default:
      return null;
  }
}

function Card({ kind, id, title }: Params) {
  const { agent } = useAgent({ agentId: AGENT_ID });
  const ws = useWorkspace();
  const state = (agent.state || {}) as PilotState;
  const meta = KIND[kind] || { label: kind, tab: "chat" as PanelTab };
  const body = <Body kind={kind} id={id} state={state} />;
  const missing = Body({ kind, id, state }) === null;
  return (
    <motion.article
      className={`artifact kind-${kind}`}
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, ease: "easeOut" }}
    >
      <header className="artifact-head">
        <span className="artifact-kind">{meta.label}</span>
        {kind !== "sources" && title && <h3 className="artifact-title">{title}</h3>}
      </header>
      {missing ? (
        <p className="muted small stale">
          A newer {meta.label.toLowerCase()} replaced this one.{" "}
          <button className="link" onClick={() => ws.openTab(meta.tab)}>Open the latest</button>
        </p>
      ) : (
        body
      )}
    </motion.article>
  );
}

export function ArtifactRenderer() {
  useRenderTool(
    {
      name: "show_artifact",
      parameters: params,
      render: ({ parameters, status }) =>
        status === "inProgress" ? (
          <div className="artifact pending"><div className="skeleton bar" /><div className="skeleton bar short" /></div>
        ) : (
          <Card {...(parameters as Params)} />
        ),
    },
    [],
  );
  return null;
}
