// Types mirror backend/paperpilot/agents/state.py and the REST models.
export const API = "/api/backend";
export const AGENT_ID = "paperpilot";

export type PaperSummary = {
  id: string;
  filename: string;
  title: string;
  authors: string | null;
  abstract: string | null;
  num_pages: number;
  num_references: number;
  sections: string[];
};

export type Activity = { agent: string; label: string; status: "running" | "done"; detail: string };

export type PilotState = {
  paper_id?: string | null;
  selection?: string | null;
  current_page?: number | null;
  activity?: Activity[];
  sources?: { id: string; tag: string; page: number; section: string; snippet: string }[];
  citations?: { id: string; title: string; mode: string; items: CitedWork[]; notes: string[] } | null;
  visuals?: Visual[];
  summary?: Record<string, any> | null;
  notes?: { id: string; title: string; page: number | null; markdown: string; quote: string }[];
  podcast?: { id: string; title: string; minutes: number; segments: { speaker: string; text: string }[] } | null;
};

export type CitedWork = {
  id: string; n: number; verified: boolean; title: string; authors: string[]; year: number | null;
  venue: string | null; url: string | null; pdf_url: string | null; source: string;
  citation_count: number | null; influential: boolean | null; why: string; relation: string; summary: string | null;
};

export type Visual = {
  id: string; title: string; summary: string; mermaid: string; page: number | null;
  concepts: { term: string; explanation: string; analogy?: string | null }[];
  steps: { title: string; detail: string }[];
  chart: { title: string; kind: string; series: { name: string; points: { label: string; value: number }[] }[] } | null;
};

export async function uploadPaper(file: File): Promise<PaperSummary> {
  const body = new FormData();
  body.append("file", file);
  const res = await fetch(`${API}/papers`, { method: "POST", body });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `Upload failed (${res.status})`);
  return res.json();
}

export async function listPapers(): Promise<PaperSummary[]> {
  const res = await fetch(`${API}/papers`, { cache: "no-store" });
  return res.ok ? res.json() : [];
}
