"use client";
// "About this research" dialog: the project's patent filing and inventors.
// Institutional affiliations only (no personal addresses) since the page is public.
import { useEffect, useRef, useState } from "react";

const INVENTORS: { name: string; affiliation?: string }[] = [
  { name: "Dr. Rasmikanta Pati", affiliation: "Assistant Professor, SUIIT, Sambalpur University, Jyoti Vihar, Odisha" },
  { name: "Surya Sourav Parida", affiliation: "AI Engineer, Finlens AI" },
  { name: "Mr. Pradyumna Kumar Ratha", affiliation: "Assistant Professor, Dept. of Computer Science & Engineering, SUIIT, Sambalpur University" },
  { name: "Dr. Sushree Subhaprada Pradhan", affiliation: "Assistant Professor, Dept. of Computer Science & Engineering, SUIIT, Sambalpur University" },
  { name: "Dr. Ram Chandra Barik", affiliation: "Associate Professor, Dept. of Computer Science & Engineering, C. V. Raman Global University" },
];

export function ResearchInfoButton({ label = "About this research" }: { label?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button className="info-btn" onClick={() => setOpen(true)} aria-haspopup="dialog" title="About this research project">
        <span className="info-i" aria-hidden>i</span>
        <span className="info-label">{label}</span>
      </button>
      {open && <ResearchInfoDialog onClose={() => setOpen(false)} />}
    </>
  );
}

function ResearchInfoDialog({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    ref.current?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal research" role="dialog" aria-modal="true" aria-labelledby="research-title" tabIndex={-1} ref={ref}>
        <button className="modal-close" onClick={onClose} aria-label="Close">×</button>
        <div className="eyebrow">Research project · Patent application</div>
        <h2 id="research-title">PaperPilot: Innovative Content Generation Methodology using Customized Gen-AI Models</h2>

        <dl className="facts">
          <div><dt>Jurisdiction</dt><dd>India · The Patents Act, 1970 &amp; The Patents Rules, 2003</dd></div>
          <div><dt>Filing</dt><dd>Request for early publication (Form 9) under section 11A(2) and rule 24A</dd></div>
          <div><dt>Dated</dt><dd>2 November 2025</dd></div>
          <div><dt>Office</dt><dd>The Patent Office, Kolkata</dd></div>
        </dl>

        <h3>Inventors</h3>
        <ol className="inventors">
          {INVENTORS.map((p) => (
            <li key={p.name}>
              <span className="inv-name">{p.name}</span>
              {p.affiliation && <span className="inv-aff">{p.affiliation}</span>}
            </li>
          ))}
        </ol>

        <p className="fine">
          This software is the working implementation of the methodology: a supervisor that routes each request to specialised
          agents (reader, citation scout, visual explainer, summarizer, note taker, podcaster), grounded in the uploaded paper.
        </p>
      </div>
    </div>
  );
}
