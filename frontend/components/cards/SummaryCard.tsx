"use client";
import { motion } from "motion/react";
import { useState } from "react";
import type { Summary } from "@/lib/api";
import { useWorkspace } from "../workspace";

function Block({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <section className="sum-block">
      <h4>{label}</h4>
      {children}
    </section>
  );
}

export function SummaryCard({ summary }: { summary: Summary }) {
  const ws = useWorkspace();
  const [open, setOpen] = useState<number | null>(null);
  const list = (items: string[]) => (
    <ul className="sum-list">
      {items.map((x, i) => (
        <motion.li key={i} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.05 * i }}>{x}</motion.li>
      ))}
    </ul>
  );
  return (
    <div className="summary">
      <div className="tldr">
        <span className="tldr-label">TL;DR</span>
        <p>{summary.tldr}</p>
      </div>
      {summary.problem && <Block label="Problem"><p>{summary.problem}</p></Block>}
      {summary.contributions?.length > 0 && (
        <Block label={summary.scope === "selection" ? "Key points" : "Contributions"}>
          <ol className="sum-list numbered">
            {summary.contributions.map((c, i) => <li key={i}>{c}</li>)}
          </ol>
        </Block>
      )}
      {summary.method && <Block label="Method"><p>{summary.method}</p></Block>}
      {summary.results?.length > 0 && <Block label="Results">{list(summary.results)}</Block>}
      {summary.limitations?.length > 0 && <Block label="Limitations">{list(summary.limitations)}</Block>}
      {summary.who_should_read && <Block label="Who should read it"><p>{summary.who_should_read}</p></Block>}
      {summary.scope === "paper" && summary.sections?.length > 0 && (
        <Block label={`Section by section · ${summary.sections.length}`}>
          <div className="sections">
            {summary.sections.map((s, i) => (
              <div key={s.section + i} className={`section-row ${open === i ? "open" : ""}`}>
                <button className="section-head" onClick={() => setOpen(open === i ? null : i)} aria-expanded={open === i}>
                  <span className="caret">{open === i ? "▾" : "▸"}</span>
                  <span className="section-name">{s.section}</span>
                  {s.page ? (
                    <span
                      className="page-tag"
                      role="link"
                      onClick={(e) => {
                        e.stopPropagation();
                        ws.goToPage(s.page!);
                      }}
                    >
                      p.{s.page}
                    </span>
                  ) : null}
                </button>
                {open === i && (
                  <motion.div className="section-body" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }}>
                    <p>{s.summary}</p>
                    {s.key_points?.length > 0 && <ul className="sum-list">{s.key_points.map((k, j) => <li key={j}>{k}</li>)}</ul>}
                  </motion.div>
                )}
              </div>
            ))}
          </div>
        </Block>
      )}
    </div>
  );
}
