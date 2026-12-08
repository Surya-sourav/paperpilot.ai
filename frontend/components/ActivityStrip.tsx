"use client";
// The supervisor's plan and each agent's live status, from state.activity.
import { AnimatePresence, motion } from "motion/react";
import type { Activity } from "@/lib/api";

const LABELS: Record<string, string> = {
  supervisor: "Supervisor",
  reader: "Paper Reader",
  citation_scout: "Citation Scout",
  visual_explainer: "Visual Explainer",
  summarizer: "Summarizer",
  note_taker: "Note Taker",
  podcaster: "Podcaster",
};

type Chip = { agent: string; label: string; status: "running" | "done" | "queued"; detail: string };

export function planChips(activity: Activity[], running: boolean): Chip[] {
  const sup = activity.find((a) => a.agent === "supervisor");
  const planned = sup?.detail.startsWith("Plan:")
    ? sup.detail.replace(/^Plan:\s*/, "").split(/\s*→\s*/).map((s) => s.trim().replace(/\s+/g, "_"))
    : [];
  const byAgent = new Map(activity.map((a) => [a.agent, a]));
  const chips: Chip[] = [];
  if (running && !sup) chips.push({ agent: "supervisor", label: "Supervisor", status: "running", detail: "Planning…" });
  else if (sup) chips.push({ agent: "supervisor", label: "Supervisor", status: "done", detail: planned.length ? "Planned" : sup.detail });
  const seen = new Set<string>(["supervisor"]);
  for (const agent of planned) {
    if (seen.has(agent)) continue;
    seen.add(agent);
    const a = byAgent.get(agent);
    if (a) chips.push({ agent, label: a.label, status: a.status === "running" && !running ? "done" : a.status, detail: a.detail });
    else if (running) chips.push({ agent, label: LABELS[agent] || agent, status: "queued", detail: "Queued" });
  }
  for (const a of activity) {
    if (!seen.has(a.agent)) chips.push({ ...a, status: a.status === "running" && !running ? "done" : a.status });
  }
  return chips;
}

export function ActivityStrip({ activity, running }: { activity: Activity[]; running: boolean }) {
  const chips = planChips(activity, running);
  if (!chips.length) {
    return <div className="activity-strip empty muted">Agents idle · select text in the PDF or ask a question</div>;
  }
  return (
    <div className="activity-strip" aria-live="polite">
      <AnimatePresence initial={false}>
        {chips.map((c, i) => (
          <motion.div
            key={c.agent}
            layout
            initial={{ opacity: 0, y: -6, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.25, delay: i * 0.04 }}
            className={`agent-chip ${c.status}`}
            title={c.detail}
          >
            {i > 0 && <span className="chip-arrow">→</span>}
            <span className="chip-label">{c.label}</span>
            <span className="chip-status">
              {c.status === "running" ? <span className="spinner small" /> : c.status === "done" ? "✓" : "…"}
            </span>
            <span className="chip-detail">{c.detail}</span>
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}
