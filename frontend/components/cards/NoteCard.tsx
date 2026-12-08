"use client";
import { useState } from "react";
import type { Note } from "@/lib/api";
import { useWorkspace } from "../workspace";
import { Markdown } from "./Markdown";

/** The note's markdown minus its leading "## title" and "*Page n*" lines (shown in the header). */
export function noteBody(markdown: string) {
  return markdown.replace(/^##\s.*\n/, "").replace(/^\*Page \d+\*\s*\n/, "").trim();
}

export function NoteCard({ note }: { note: Note }) {
  const ws = useWorkspace();
  const [copied, setCopied] = useState(false);
  return (
    <div className="note">
      <Markdown content={noteBody(note.markdown)} className="note-md" />
      <div className="card-actions">
        <button onClick={() => ws.openTab("notes")}>Open in notebook</button>
        {note.page ? <button onClick={() => ws.goToPage(note.page!)}>Go to p.{note.page}</button> : null}
        <button
          className="ghost"
          onClick={async () => {
            await navigator.clipboard?.writeText(note.markdown);
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          }}
        >
          {copied ? "Copied" : "Copy markdown"}
        </button>
      </div>
    </div>
  );
}
