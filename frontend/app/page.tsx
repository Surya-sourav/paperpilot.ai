"use client";
// Library landing page → paper workspace (PDF + agent chat). The open paper is kept
// in the URL (?paper=<id>), so a reload reopens it on the same thread (thread = paper id).
import { useEffect, useState } from "react";
import { Library } from "@/components/Library";
import { PaperWorkspace } from "@/components/PaperWorkspace";
import { PaperSummary, getPaper } from "@/lib/api";

export default function Home() {
  const [paper, setPaper] = useState<PaperSummary | null>(null);
  const [restoring, setRestoring] = useState(true);

  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("paper");
    if (!id) {
      setRestoring(false);
      return;
    }
    getPaper(id).then((p) => {
      if (p) setPaper(p);
      else window.history.replaceState(null, "", window.location.pathname);
      setRestoring(false);
    });
  }, []);

  const open = (p: PaperSummary | null) => {
    setPaper(p);
    const url = p ? `?paper=${encodeURIComponent(p.id)}` : window.location.pathname;
    window.history.pushState(null, "", url);
  };

  useEffect(() => {
    const onPop = () => {
      const id = new URLSearchParams(window.location.search).get("paper");
      if (!id) setPaper(null);
      else getPaper(id).then((p) => setPaper(p));
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  if (restoring) {
    return (
      <main className="center-screen">
        <span className="spinner" /> <span className="muted">Opening your paper…</span>
      </main>
    );
  }
  if (!paper) return <Library onOpen={open} />;
  return <PaperWorkspace key={paper.id} paper={paper} onClose={() => open(null)} />;
}
