"use client";
// Landing page: upload (drag-and-drop, with progress) and the reading list of uploaded papers.
import { useEffect, useRef, useState } from "react";
import { Health, PaperSummary, getHealth, listPapers, uploadPaperWithProgress } from "@/lib/api";
import { ResearchInfoButton } from "./ResearchInfo";
import { ThemeToggle } from "./ThemeToggle";

const CAPABILITIES: [string, string][] = [
  ["Answers with page citations", "Every claim is tagged to a passage; click the tag to jump to it in the PDF."],
  ["References that actually exist", "Cited works are resolved through Semantic Scholar, Crossref and arXiv, each with a link."],
  ["Explanations you can see", "Method diagrams, key terms, a step-by-step walkthrough and charts of the reported numbers."],
  ["Notes from a highlight", "Select a passage and get structured study notes, editable and exportable as PDF."],
  ["A summary and a podcast", "A section-by-section digest, and a two-voice audio episode for the commute."],
];

export function Library({ onOpen }: { onOpen: (paper: PaperSummary) => void }) {
  const [papers, setPapers] = useState<PaperSummary[] | null>(null);
  const [health, setHealth] = useState<Health | null | undefined>(undefined);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    listPapers().then(setPapers);
    getHealth().then(setHealth);
  }, []);

  const upload = async (file?: File | null) => {
    if (!file) return;
    if (file.type && file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf")) {
      setError("That file isn't a PDF.");
      return;
    }
    setError(null);
    setProgress(0);
    try {
      const paper = await uploadPaperWithProgress(file, (f) => setProgress(f));
      setProgress(1);
      onOpen(paper);
    } catch (e) {
      setError((e as Error).message);
      setProgress(null);
    }
  };

  const uploading = progress !== null;

  return (
    <div className="landing">
      <header className="masthead">
        <span className="wordmark">PaperPilot</span>
        <span className="grow" />
        {health === null && <span className="status bad"><i />Backend unreachable</span>}
        {health && (
          <span className={`status ${health.offline ? "warn" : "ok"}`} title={health.offline ? "No model configured: extractive answers" : `Model: ${health.model}`}>
            <i />{health.offline ? "Offline mode" : "Model connected"}
          </span>
        )}
        <ResearchInfoButton />
        <ThemeToggle />
      </header>

      <main className="landing-grid">
        <section className="intro">
          <p className="eyebrow">A reading companion for research papers</p>
          <h1>Read a paper closely, with help that shows its sources.</h1>
          <p className="lede">
            Upload a PDF and ask questions about it. Specialised assistants answer from the paper itself, track down the
            works it cites, draw out the method, and turn the passages you highlight into notes.
          </p>
          <ol className="capabilities">
            {CAPABILITIES.map(([title, text], i) => (
              <li key={title}>
                <span className="cap-num">{String(i + 1).padStart(2, "0")}</span>
                <div>
                  <div className="cap-title">{title}</div>
                  <div className="cap-text">{text}</div>
                </div>
              </li>
            ))}
          </ol>
        </section>

        <section className="side">
          <div
            className={`dropzone ${drag ? "drag" : ""} ${uploading ? "busy" : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              upload(e.dataTransfer.files?.[0]);
            }}
            onClick={() => !uploading && input.current?.click()}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && !uploading && input.current?.click()}
          >
            <input ref={input} type="file" accept="application/pdf" hidden onChange={(e) => upload(e.target.files?.[0])} />
            {uploading ? (
              <>
                <div className="drop-title">{progress! < 1 ? `Uploading · ${Math.round(progress! * 100)}%` : "Reading the paper…"}</div>
                <div className="progress"><div className="progress-bar" style={{ width: `${Math.max(3, progress! * 100)}%` }} /></div>
                <div className="drop-sub">Extracting sections and references, building the search index.</div>
              </>
            ) : (
              <>
                <svg className="drop-icon" viewBox="0 0 24 24" aria-hidden><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5M12 18v-6M9 15l3-3 3 3" /></svg>
                <div className="drop-title">Open a PDF</div>
                <div className="drop-sub">Drop it here or click to browse · up to 50 MB</div>
              </>
            )}
          </div>
          {error && <p className="error-text">{error}</p>}

          <div className="reading-list">
            <div className="list-head">
              <span>Library</span>
              {papers && papers.length > 0 && <span className="muted">{papers.length}</span>}
            </div>
            {papers === null ? (
              <div className="list-empty muted">Loading…</div>
            ) : papers.length === 0 ? (
              <div className="list-empty muted">Papers you open will be listed here.</div>
            ) : (
              <ul>
                {papers.map((p) => (
                  <li key={p.id}>
                    <button className="paper-row" onClick={() => onOpen(p)}>
                      <span className="paper-title">{p.title}</span>
                      {p.authors && <span className="paper-authors">{p.authors}</span>}
                      <span className="paper-meta">
                        {p.num_pages} pp · {p.num_references} refs · {p.sections.length} sections
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>
      </main>

      <footer className="colophon">
        <span>PaperPilot is a research project; an Indian patent application covers its methodology.</span>
        <ResearchInfoButton label="Inventors & filing" />
      </footer>
    </div>
  );
}
