"use client";
// pdf.js viewer (react-pdf): continuous scroll, zoom, page indicator, text-layer
// selection capture with a floating action toolbar, and goToPage/highlight for
// [S#] chips and source lists. Loaded with next/dynamic (ssr: false).
import { useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import "react-pdf/dist/Page/AnnotationLayer.css";

pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();

export type PdfViewerHandle = {
  goToPage: (page: number) => void;
  highlight: (text: string, page?: number | null) => void;
};

export type SelectionInfo = { text: string; page: number };

type Props = {
  url: string;
  onSelection: (sel: SelectionInfo) => void;
  onCommand: (command: string) => void;
  onPageChange?: (page: number) => void;
  onLoaded?: (numPages: number) => void;
  /** Receives goToPage/highlight (a prop, because next/dynamic does not forward refs). */
  handle?: React.Ref<PdfViewerHandle>;
};

const MAX_SELECTION = 4000;
const ZOOMS = [0.5, 0.67, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2];
const RENDER_WINDOW = 3; // pages rendered around the current one; the rest are sized placeholders

type Toolbar = { top: number; left: number; below: boolean; page: number };

const norm = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");

function isTyping(target: EventTarget | null) {
  const el = target as HTMLElement | null;
  return !!el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.isContentEditable);
}

export function PdfViewer({ url, onSelection, onCommand, onPageChange, onLoaded, handle }: Props) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLDivElement>(null);
  const toolbarRef = useRef<HTMLDivElement>(null);
  const pageEls = useRef(new Map<number, HTMLDivElement>());
  const [numPages, setNumPages] = useState(0);
  const [ratio, setRatio] = useState(1.294); // height / width of page 1 (A4-ish until known)
  const [fitWidth, setFitWidth] = useState(600);
  const [zoomIdx, setZoomIdx] = useState(ZOOMS.indexOf(1));
  const [page, setPage] = useState(1);
  const [pageInput, setPageInput] = useState("1");
  const [toolbar, setToolbar] = useState<Toolbar | null>(null);
  const [asking, setAsking] = useState(false);
  const [question, setQuestion] = useState("");
  const [loadError, setLoadError] = useState<string | null>(null);
  const highlightTimer = useRef<number | null>(null);

  const zoom = ZOOMS[zoomIdx];
  const width = Math.max(240, Math.round(fitWidth * zoom));

  // Fit-to-width follows the pane size.
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setFitWidth(Math.min(1100, el.clientWidth - 40)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const scrollToPage = useCallback((n: number, smooth = true) => {
    const el = pageEls.current.get(n);
    const sc = scrollRef.current;
    if (!el || !sc) return;
    sc.scrollTo({ top: el.offsetTop - 12, behavior: smooth ? "smooth" : "auto" });
  }, []);

  const goToPage = useCallback(
    (n: number) => {
      if (!numPages) return;
      const p = Math.min(Math.max(1, Math.round(n)), numPages);
      setPage(p);
      scrollToPage(p);
    },
    [numPages, scrollToPage],
  );

  // Track the page in view.
  const onScroll = useCallback(() => {
    const sc = scrollRef.current;
    if (!sc) return;
    const probe = sc.scrollTop + sc.clientHeight * 0.35;
    let current = 1;
    for (const [n, el] of pageEls.current) {
      if (el.offsetTop <= probe) current = Math.max(current, n);
    }
    setPage((p) => (p === current ? p : current));
  }, []);

  useEffect(() => {
    setPageInput(String(page));
    onPageChange?.(page);
  }, [page, onPageChange]);

  // Keep the reading position when zooming.
  const zoomTo = useCallback(
    (idx: number) => {
      const keep = page;
      setZoomIdx(Math.min(Math.max(0, idx), ZOOMS.length - 1));
      setToolbar(null);
      requestAnimationFrame(() => requestAnimationFrame(() => scrollToPage(keep, false)));
    },
    [page, scrollToPage],
  );

  // ---- highlight -------------------------------------------------------------
  const clearHighlights = () => {
    contentRef.current?.querySelectorAll(".pp-hl").forEach((el) => el.classList.remove("pp-hl"));
  };

  const findInPage = useCallback((n: number, words: string[]): HTMLElement[] | null => {
    const pageEl = pageEls.current.get(n);
    if (!pageEl) return null;
    const spans = Array.from(pageEl.querySelectorAll<HTMLElement>(".textLayer span")).filter((s) => s.children.length === 0);
    if (!spans.length) return null;
    let joined = "";
    const starts: number[] = [];
    for (const s of spans) {
      starts.push(joined.length);
      joined += norm(s.textContent || "");
    }
    for (const count of [12, 8, 5]) {
      const needle = norm(words.slice(0, count).join(" "));
      if (needle.length < 8) continue;
      const at = joined.indexOf(needle);
      if (at < 0) continue;
      const end = at + needle.length;
      return spans.filter((_, i) => {
        const a = starts[i];
        const b = i + 1 < starts.length ? starts[i + 1] : joined.length;
        return b > at && a < end;
      });
    }
    return null;
  }, []);

  const highlight = useCallback(
    (text: string, targetPage?: number | null) => {
      const words = text.replace(/^\s*\(p\.\d+[^)]*\)\s*/, "").replace(/…$/, "").split(/\s+/).filter(Boolean);
      if (!words.length) return;
      if (targetPage) goToPage(targetPage);
      if (highlightTimer.current) window.clearTimeout(highlightTimer.current);
      let tries = 0;
      const attempt = () => {
        const candidates = targetPage ? [targetPage] : Array.from(pageEls.current.keys()).sort((a, b) => Math.abs(a - page) - Math.abs(b - page));
        for (const n of candidates) {
          const hits = findInPage(n, words);
          if (hits && hits.length) {
            clearHighlights();
            hits.forEach((h) => h.classList.add("pp-hl"));
            const sc = scrollRef.current;
            const first = hits[0];
            if (sc && first) {
              const top = first.getBoundingClientRect().top - sc.getBoundingClientRect().top + sc.scrollTop;
              sc.scrollTo({ top: Math.max(0, top - sc.clientHeight * 0.3), behavior: "smooth" });
            }
            highlightTimer.current = window.setTimeout(clearHighlights, 6000);
            return;
          }
        }
        // The page's text layer may still be rendering: retry for ~3s.
        if (++tries < 12) highlightTimer.current = window.setTimeout(attempt, 250);
      };
      attempt();
    },
    [findInPage, goToPage, page],
  );

  useImperativeHandle(handle, () => ({ goToPage, highlight }), [goToPage, highlight]);

  // ---- selection capture -----------------------------------------------------------
  const captureSelection = useCallback(
    (e?: Event) => {
      if (e && toolbarRef.current?.contains(e.target as Node)) return;
      const sel = window.getSelection();
      if (!sel || sel.isCollapsed || sel.rangeCount === 0) {
        setToolbar(null);
        setAsking(false);
        return;
      }
      const text = sel.toString().replace(/\s+/g, " ").trim();
      if (text.length < 3) return;
      const range = sel.getRangeAt(0);
      const start = range.startContainer;
      const startEl = start instanceof Element ? start : start.parentElement;
      const pageEl = startEl?.closest<HTMLElement>("[data-page]");
      const content = contentRef.current;
      if (!pageEl || !content || !content.contains(pageEl)) return;
      const n = Number(pageEl.dataset.page) || 1;
      const rects = Array.from(range.getClientRects()).filter((r) => r.width > 0 && r.height > 0);
      const box = content.getBoundingClientRect();
      const first = rects[0] || range.getBoundingClientRect();
      const last = rects[rects.length - 1] || first;
      const below = first.top - box.top < 60;
      const half = Math.min(230, box.width / 2 - 8);
      setToolbar({
        top: below ? last.bottom - box.top + 10 : first.top - box.top - 10,
        left: Math.min(Math.max(first.left + first.width / 2 - box.left, half), box.width - half),
        below,
        page: n,
      });
      setAsking(false);
      setQuestion("");
      onSelection({ text: text.slice(0, MAX_SELECTION), page: n });
    },
    [onSelection],
  );

  useEffect(() => {
    const sc = scrollRef.current;
    if (!sc) return;
    const up = (e: Event) => {
      // Check now: a toolbar click unmounts the toolbar before a deferred check would run.
      if (toolbarRef.current?.contains(e.target as Node)) return;
      window.setTimeout(() => captureSelection(), 0);
    };
    const key = (e: KeyboardEvent) => {
      if (e.shiftKey) up(e);
    };
    sc.addEventListener("mouseup", up);
    sc.addEventListener("keyup", key);
    return () => {
      sc.removeEventListener("mouseup", up);
      sc.removeEventListener("keyup", key);
    };
  }, [captureSelection]);

  // Keyboard: [ / ] previous / next page, Escape hides the toolbar.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setToolbar(null);
        setAsking(false);
        return;
      }
      if (isTyping(e.target) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "]") goToPage(page + 1);
      else if (e.key === "[") goToPage(page - 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [goToPage, page]);

  const run = (command: string) => {
    setToolbar(null);
    setAsking(false);
    onCommand(command);
  };

  const onLoad = useCallback(
    async (pdf: { numPages: number; getPage: (n: number) => Promise<{ getViewport: (o: { scale: number }) => { width: number; height: number } }> }) => {
      setNumPages(pdf.numPages);
      setLoadError(null);
      onLoaded?.(pdf.numPages);
      try {
        const first = await pdf.getPage(1);
        const vp = first.getViewport({ scale: 1 });
        if (vp.width > 0) setRatio(vp.height / vp.width);
      } catch {
        /* keep the default ratio */
      }
    },
    [onLoaded],
  );

  const pages = useMemo(() => Array.from({ length: numPages }, (_, i) => i + 1), [numPages]);
  const placeholderHeight = Math.round(width * ratio);

  return (
    <div className="pdf-viewer">
      <div className="pdf-toolbar">
        <div className="pdf-nav">
          <button className="icon-btn" onClick={() => goToPage(page - 1)} disabled={page <= 1} title="Previous page ([)" aria-label="Previous page">‹</button>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              goToPage(Number(pageInput) || page);
            }}
          >
            <input
              className="page-input"
              value={pageInput}
              onChange={(e) => setPageInput(e.target.value.replace(/\D/g, ""))}
              onBlur={() => setPageInput(String(page))}
              aria-label="Page number"
            />
          </form>
          <span className="muted">/ {numPages || "–"}</span>
          <button className="icon-btn" onClick={() => goToPage(page + 1)} disabled={!numPages || page >= numPages} title="Next page (])" aria-label="Next page">›</button>
        </div>
        <div className="pdf-zoom">
          <button className="icon-btn" onClick={() => zoomTo(zoomIdx - 1)} disabled={zoomIdx === 0} aria-label="Zoom out">−</button>
          <button className="zoom-label" onClick={() => zoomTo(ZOOMS.indexOf(1))} title="Fit width">{Math.round(zoom * 100)}%</button>
          <button className="icon-btn" onClick={() => zoomTo(zoomIdx + 1)} disabled={zoomIdx === ZOOMS.length - 1} aria-label="Zoom in">+</button>
        </div>
        <span className="pdf-hint muted">Select text to ask, explain, cite or take notes</span>
      </div>

      <div className="pdf-scroll" ref={scrollRef} onScroll={onScroll}>
        <div className="pdf-content" ref={contentRef}>
          <Document
            file={url}
            onLoadSuccess={onLoad as never}
            onLoadError={(e) => setLoadError(e.message)}
            loading={<div className="pdf-status"><span className="spinner" /> Loading PDF…</div>}
            error={<div className="pdf-status error">Couldn’t load this PDF. {loadError}</div>}
          >
            {pages.map((n) => (
              <div
                key={n}
                data-page={n}
                className="pdf-page"
                ref={(el) => {
                  if (el) pageEls.current.set(n, el);
                  else pageEls.current.delete(n);
                }}
                style={{ width, minHeight: placeholderHeight }}
              >
                {Math.abs(n - page) <= RENDER_WINDOW ? (
                  <Page
                    pageNumber={n}
                    width={width}
                    renderTextLayer
                    renderAnnotationLayer
                    loading={<div className="page-loading" style={{ height: placeholderHeight }} />}
                  />
                ) : (
                  <div className="page-loading" style={{ height: placeholderHeight }} />
                )}
                <span className="page-badge">{n}</span>
              </div>
            ))}
          </Document>

          {toolbar && (
            <div
              ref={toolbarRef}
              className={`selection-toolbar ${toolbar.below ? "below" : ""}`}
              style={{ top: toolbar.top, left: toolbar.left }}
              onMouseDown={(e) => {
                if ((e.target as HTMLElement).tagName !== "INPUT") e.preventDefault(); // keep the text selected
              }}
            >
              {asking ? (
                <form
                  className="ask-form"
                  onSubmit={(e) => {
                    e.preventDefault();
                    run(`/ask ${question.trim() || "Explain this passage in plain language"}`);
                  }}
                >
                  <input
                    autoFocus
                    value={question}
                    onChange={(e) => setQuestion(e.target.value)}
                    placeholder="Ask about this passage…"
                  />
                  <button type="submit" className="primary">Ask</button>
                </form>
              ) : (
                <>
                  <button onClick={() => setAsking(true)} title="Ask a question about the selection">Ask</button>
                  <button onClick={() => run("/visualize Explain the selected passage visually")} title="Diagram, concept cards and steps">Explain visually</button>
                  <button onClick={() => run("/notes")} title="Turn the selection into study notes">Magic Select</button>
                  <button onClick={() => run("/cite What do the citations in the selected passage refer to?")} title="Resolve the works cited here">Cited works</button>
                  <button onClick={() => run("/summarize Summarize the selected passage")} title="Summarize the selection">Summarize</button>
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default PdfViewer;
