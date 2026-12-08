"use client";
import { motion } from "motion/react";
import { useMemo, useState } from "react";
import type { Citations, CitedWork } from "@/lib/api";

const RELATION: Record<string, string> = {
  foundation: "Foundation",
  builds_on: "Builds on",
  extends: "Extends",
  compares: "Compared",
  contrasts: "Contrasts",
  applies: "Applies",
  dataset_or_tool: "Dataset / tool",
  survey: "Survey",
  related: "Related",
};

const SOURCE: Record<string, string> = { semantic_scholar: "Semantic Scholar", crossref: "Crossref", arxiv: "arXiv", unresolved: "Unresolved" };

type Sort = "relevance" | "year" | "citations";

function authors(a: string[]) {
  if (!a?.length) return null;
  return a.length > 3 ? `${a.slice(0, 3).join(", ")} et al.` : a.join(", ");
}

function Work({ w, index }: { w: CitedWork; index: number }) {
  return (
    <motion.li className={`work ${w.verified ? "" : "unverified"}`} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(index, 8) * 0.04 }}>
      <div className="work-top">
        <span className={`badge ${w.verified ? "ok" : "warn"}`} title={w.verified ? `Verified via ${SOURCE[w.source] || w.source}` : "Not matched to a database record"}>
          {w.verified ? "✓ Verified" : "? Unresolved"}
        </span>
        {w.influential && <span className="badge accent" title="Semantic Scholar marks this citation as highly influential">Influential</span>}
        {w.relation && w.relation !== "related" && <span className="badge">{RELATION[w.relation] || w.relation}</span>}
        {w.reference_label && <span className="ref-label">[{w.reference_label}]</span>}
      </div>
      <div className="work-title">
        {w.url ? <a href={w.url} target="_blank" rel="noreferrer">{w.title}</a> : w.title}
      </div>
      <div className="work-meta">
        {[authors(w.authors), w.venue, w.year, w.citation_count != null ? `${w.citation_count.toLocaleString()} citations` : null].filter(Boolean).join(" · ")}
      </div>
      {w.why && <p className="work-why">{w.why}</p>}
      <div className="work-links">
        {w.url && <a href={w.url} target="_blank" rel="noreferrer">{w.verified ? "Open" : "Search"} ↗</a>}
        {w.pdf_url && <a href={w.pdf_url} target="_blank" rel="noreferrer">PDF ↗</a>}
        {w.doi && <a href={`https://doi.org/${w.doi}`} target="_blank" rel="noreferrer">DOI</a>}
        {w.verified && <span className="muted">via {SOURCE[w.source] || w.source}</span>}
      </div>
    </motion.li>
  );
}

export function CitationList({ citations, compact = false }: { citations: Citations; compact?: boolean }) {
  const [verifiedOnly, setVerifiedOnly] = useState(false);
  const [sort, setSort] = useState<Sort>("relevance");
  const [showAll, setShowAll] = useState(!compact);
  const items = useMemo(() => {
    let xs = citations.items.filter((w) => !verifiedOnly || w.verified);
    if (sort === "year") xs = [...xs].sort((a, b) => (b.year ?? 0) - (a.year ?? 0));
    if (sort === "citations") xs = [...xs].sort((a, b) => (b.citation_count ?? -1) - (a.citation_count ?? -1));
    return xs;
  }, [citations.items, verifiedOnly, sort]);
  const verified = citations.items.filter((w) => w.verified).length;
  const shown = showAll ? items : items.slice(0, 4);

  return (
    <div className="citations">
      <div className="cit-bar">
        <span className="cit-count"><strong>{verified}</strong> verified{citations.items.length > verified ? ` · ${citations.items.length - verified} unresolved` : ""}</span>
        <span className="grow" />
        <label className="check">
          <input type="checkbox" checked={verifiedOnly} onChange={(e) => setVerifiedOnly(e.target.checked)} /> Verified only
        </label>
        <select value={sort} onChange={(e) => setSort(e.target.value as Sort)} aria-label="Sort">
          <option value="relevance">Relevance</option>
          <option value="year">Newest</option>
          <option value="citations">Most cited</option>
        </select>
      </div>
      {items.length === 0 ? (
        <p className="muted">No works to show.</p>
      ) : (
        <ol className="works">{shown.map((w, i) => <Work key={w.id} w={w} index={i} />)}</ol>
      )}
      {!showAll && items.length > shown.length && (
        <button className="link more" onClick={() => setShowAll(true)}>Show all {items.length}</button>
      )}
      {citations.notes?.length > 0 && (
        <ul className="provider-notes">{citations.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
      )}
    </div>
  );
}
