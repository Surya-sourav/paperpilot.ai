"use client";
// Markdown for assistant replies and notes. `[S1]`-style source tags become chips that
// jump to (and highlight) the cited passage in the PDF.
import { useAgent } from "@copilotkit/react-core/v2";
import { memo, useMemo } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { AGENT_ID, PilotState } from "@/lib/api";
import { useWorkspace } from "../workspace";

const TAG_RE = /\[(S\d+)\](?!\()/g;

function SourceChip({ tag }: { tag: string }) {
  const { agent } = useAgent({ agentId: AGENT_ID });
  const ws = useWorkspace();
  const src = ((agent.state || {}) as PilotState).sources?.find((s) => s.tag === tag);
  const page = src?.page ?? null;
  return (
    <button
      type="button"
      className="src-chip"
      title={src ? `${src.section} · page ${page ?? "?"}\n${src.snippet}` : tag}
      onClick={() => {
        if (!src) return;
        if (src.section === "Your selection" && page) ws.goToPage(page);
        else ws.highlight(src.text || src.snippet, page);
      }}
    >
      {tag.replace("S", "")}
      {page ? <span className="src-chip-page">p.{page}</span> : null}
    </button>
  );
}

const components: Components = {
  a({ href, children, ...rest }) {
    if (href?.startsWith("#pp-src-")) return <SourceChip tag={href.slice(8)} />;
    return (
      <a href={href} target="_blank" rel="noreferrer" {...rest}>
        {children}
      </a>
    );
  },
  table({ children }) {
    return (
      <div className="md-table">
        <table>{children}</table>
      </div>
    );
  },
};

export const Markdown = memo(function Markdown({ content, className = "" }: { content: string; className?: string }) {
  const text = useMemo(() => (content || "").replace(TAG_RE, "[$1](#pp-src-$1)"), [content]);
  return (
    <div className={`md ${className}`}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {text}
      </ReactMarkdown>
    </div>
  );
});

/** Drop-in for CopilotChat's assistant markdownRenderer slot. */
export function ChatMarkdown({ content }: { content: string }) {
  return <Markdown content={content} className="chat-md" />;
}
