"use client";
// Renders Mermaid on the client (mermaid is browser-only and loaded on demand),
// themed to match the app. Shows the source and the parser error if it fails.
import { useEffect, useId, useState } from "react";
import { useIsDark } from "../ThemeToggle";

type MermaidApi = typeof import("mermaid").default;
let mermaidPromise: Promise<MermaidApi> | null = null;
const loadMermaid = () => (mermaidPromise ??= import("mermaid").then((m) => m.default));

let renderQueue: Promise<unknown> = Promise.resolve(); // mermaid.render is not re-entrant

function themeFor(dark: boolean) {
  const css = getComputedStyle(document.documentElement);
  const v = (name: string, fallback: string) => css.getPropertyValue(name).trim() || fallback;
  const surface = v("--bg-elev", dark ? "#1c1b18" : "#fffefb");
  const ink = v("--ink", dark ? "#ebe7de" : "#1d1c1a");
  const line = v("--line-strong", dark ? "#403d36" : "#c9c2b4");
  const accent = v("--pp-accent", dark ? "#93b2e6" : "#24497e");
  const soft = v("--pp-accent-soft", dark ? "#1f2836" : "#e5ebf4");
  return {
    startOnLoad: false,
    securityLevel: "strict" as const,
    theme: "base" as const,
    fontFamily: v("--font", "system-ui, sans-serif"),
    flowchart: { curve: "basis" as const, htmlLabels: true, padding: 14, nodeSpacing: 36, rankSpacing: 44, useMaxWidth: true },
    themeVariables: {
      darkMode: dark,
      background: surface,
      fontSize: "14px",
      primaryColor: soft,
      primaryBorderColor: accent,
      primaryTextColor: ink,
      secondaryColor: v("--bg-sunk", dark ? "#181714" : "#ece9e1"),
      tertiaryColor: surface,
      lineColor: line,
      textColor: ink,
      mainBkg: soft,
      nodeBorder: accent,
      clusterBkg: v("--bg-sunk", dark ? "#181714" : "#f1eee7"),
      clusterBorder: line,
      edgeLabelBackground: surface,
      noteBkgColor: v("--warn-soft", "#f6ecd9"),
      noteTextColor: ink,
      actorBkg: soft,
      actorBorder: accent,
      actorTextColor: ink,
    },
  };
}

export function MermaidDiagram({ code, title }: { code: string; title?: string }) {
  const dark = useIsDark();
  const id = "mmd" + useId().replace(/[^a-zA-Z0-9]/g, "");
  const [svg, setSvg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showSource, setShowSource] = useState(false);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setError(null);
    renderQueue = renderQueue.then(async () => {
      try {
        const mermaid = await loadMermaid();
        mermaid.initialize(themeFor(dark));
        await mermaid.parse(code);
        const { svg } = await mermaid.render(`${id}-${dark ? "d" : "l"}`, code);
        if (!cancelled) setSvg(svg);
      } catch (e) {
        document.getElementById(`d${id}-${dark ? "d" : "l"}`)?.remove(); // mermaid leaves an error node behind
        if (!cancelled) {
          setSvg(null);
          setError(String((e as Error)?.message || e).split("\n").slice(0, 4).join("\n"));
        }
      }
    });
    return () => {
      cancelled = true;
    };
  }, [code, dark, id]);

  const sourceVisible = error ? !showSource : showSource; // failed diagrams show their source by default

  const download = () => {
    if (!svg) return;
    const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(title || "diagram").replace(/[^\w-]+/g, "-").toLowerCase()}.svg`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  };

  return (
    <div className="diagram">
      {svg ? (
        <div className="diagram-canvas" onClick={() => setExpanded(true)} title="Click to enlarge" dangerouslySetInnerHTML={{ __html: svg }} />
      ) : error ? (
        <div className="diagram-error">
          <strong>Couldn’t draw this diagram.</strong>
          <pre>{error}</pre>
        </div>
      ) : (
        <div className="diagram-loading skeleton" />
      )}
      <div className="diagram-actions">
        <button className="link" onClick={() => setShowSource((s) => !s)}>{sourceVisible ? "Hide source" : "Source"}</button>
        {svg && <button className="link" onClick={() => setExpanded(true)}>Enlarge</button>}
        {svg && <button className="link" onClick={download}>Download SVG</button>}
      </div>
      {sourceVisible && <pre className="diagram-source">{code}</pre>}

      {expanded && svg && (
        <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && setExpanded(false)}>
          <div className="modal diagram-modal" role="dialog" aria-modal="true" aria-label={title || "Diagram"}>
            <button className="modal-close" onClick={() => setExpanded(false)} aria-label="Close">×</button>
            {title && <h2>{title}</h2>}
            <div className="diagram-canvas large" dangerouslySetInnerHTML={{ __html: svg }} />
          </div>
        </div>
      )}
    </div>
  );
}

export default MermaidDiagram;
