"use client";
import type { Source } from "@/lib/api";
import { useWorkspace } from "../workspace";

export function SourcesList({ sources }: { sources: Source[] }) {
  const ws = useWorkspace();
  if (!sources.length) return <p className="muted">No sources yet. Ask a question about the paper.</p>;
  return (
    <ol className="sources">
      {sources.map((s) => (
        <li key={s.id}>
          <button
            className="source"
            onClick={() => (s.section === "Your selection" ? s.page && ws.goToPage(s.page) : ws.highlight(s.text || s.snippet, s.page))}
            title="Show this passage in the PDF"
          >
            <span className="src-chip static">{s.tag.replace("S", "")}</span>
            <span className="source-body">
              <span className="source-head">
                <span className="source-section">{s.section}</span>
                {s.page ? <span className="page-tag">p.{s.page}</span> : null}
              </span>
              <span className="source-snippet">{s.snippet}</span>
            </span>
          </button>
        </li>
      ))}
    </ol>
  );
}
