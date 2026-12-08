"use client";
// Visual Explainer output: diagram, key terms (cards that turn over to an analogy),
// a step-by-step walkthrough and, when the paper reports numbers, a chart.
import { AnimatePresence, motion } from "motion/react";
import dynamic from "next/dynamic";
import { useState } from "react";
import type { Concept, Visual } from "@/lib/api";
import { useWorkspace } from "../workspace";

const MermaidDiagram = dynamic(() => import("./MermaidDiagram"), { ssr: false, loading: () => <div className="diagram-loading skeleton" /> });
const ResultsChart = dynamic(() => import("./ResultsChart"), { ssr: false, loading: () => <div className="diagram-loading skeleton" /> });

type View = "diagram" | "terms" | "steps" | "chart";

export function VisualCard({ visual }: { visual: Visual }) {
  const views: { id: View; label: string }[] = [
    { id: "diagram", label: "Diagram" },
    ...(visual.concepts.length ? [{ id: "terms" as const, label: `Key terms · ${visual.concepts.length}` }] : []),
    ...(visual.steps.length ? [{ id: "steps" as const, label: `Walkthrough · ${visual.steps.length}` }] : []),
    ...(visual.chart?.series?.length ? [{ id: "chart" as const, label: "Chart" }] : []),
  ];
  const [view, setView] = useState<View>("diagram");
  const ws = useWorkspace();

  return (
    <div className="visual">
      <p className="lead">{visual.summary}</p>
      <div className="seg" role="tablist">
        {views.map((v) => (
          <button key={v.id} role="tab" aria-selected={view === v.id} className={view === v.id ? "on" : ""} onClick={() => setView(v.id)}>
            {view === v.id && <motion.span layoutId={`seg-${visual.id}`} className="seg-bg" transition={{ type: "spring", bounce: 0.15, duration: 0.4 }} />}
            <span className="seg-label">{v.label}</span>
          </button>
        ))}
        {visual.page ? (
          <button className="link page-link" onClick={() => ws.goToPage(visual.page!)}>p.{visual.page} ↗</button>
        ) : null}
      </div>
      <AnimatePresence mode="wait" initial={false}>
        <motion.div key={view} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.18 }}>
          {view === "diagram" && <MermaidDiagram code={visual.mermaid} title={visual.title} />}
          {view === "terms" && <ConceptGrid concepts={visual.concepts} />}
          {view === "steps" && <Stepper steps={visual.steps} />}
          {view === "chart" && visual.chart && <ResultsChart chart={visual.chart} />}
        </motion.div>
      </AnimatePresence>
    </div>
  );
}

function ConceptGrid({ concepts }: { concepts: Concept[] }) {
  return (
    <div className="concepts">
      {concepts.map((c, i) => (
        <ConceptCard key={c.term + i} concept={c} index={i} />
      ))}
    </div>
  );
}

function ConceptCard({ concept, index }: { concept: Concept; index: number }) {
  const [flipped, setFlipped] = useState(false);
  const canFlip = !!concept.analogy;
  return (
    <motion.button
      type="button"
      className={`concept ${canFlip ? "flippable" : ""}`}
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: index * 0.06, duration: 0.3 }}
      onClick={() => canFlip && setFlipped((f) => !f)}
      aria-pressed={canFlip ? flipped : undefined}
    >
      <motion.div className="concept-inner" animate={{ rotateY: flipped ? 180 : 0 }} transition={{ duration: 0.45, ease: [0.3, 0.7, 0.2, 1] }}>
        <div className="concept-face">
          <div className="concept-term">{concept.term}</div>
          <div className="concept-text">{concept.explanation}</div>
          {canFlip && <div className="concept-hint">Analogy ↻</div>}
        </div>
        {canFlip && (
          <div className="concept-face back">
            <div className="concept-term">Think of it like…</div>
            <div className="concept-text">{concept.analogy}</div>
          </div>
        )}
      </motion.div>
    </motion.button>
  );
}

function Stepper({ steps }: { steps: { title: string; detail: string }[] }) {
  const [i, setI] = useState(0);
  const step = steps[i];
  return (
    <div className="stepper">
      <div className="stepper-track" aria-hidden>
        {steps.map((_, n) => (
          <button key={n} className={`dot ${n === i ? "on" : n < i ? "past" : ""}`} onClick={() => setI(n)} aria-label={`Step ${n + 1}`} />
        ))}
      </div>
      <AnimatePresence mode="wait" initial={false}>
        <motion.div key={i} className="step" initial={{ opacity: 0, x: 14 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -14 }} transition={{ duration: 0.2 }}>
          <div className="step-num">Step {i + 1} of {steps.length}</div>
          <div className="step-title">{step.title.replace(/^Step \d+:?\s*/i, "") || `Step ${i + 1}`}</div>
          <p className="step-detail">{step.detail}</p>
        </motion.div>
      </AnimatePresence>
      <div className="stepper-nav">
        <button onClick={() => setI((n) => Math.max(0, n - 1))} disabled={i === 0}>← Previous</button>
        <div className="stepper-progress"><div style={{ width: `${((i + 1) / steps.length) * 100}%` }} /></div>
        <button className="primary" onClick={() => setI((n) => Math.min(steps.length - 1, n + 1))} disabled={i === steps.length - 1}>Next →</button>
      </div>
    </div>
  );
}
