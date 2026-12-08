// Types mirror backend/paperpilot/agents/state.py and the agents' artifact dicts.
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
export type PlanStep = { agent: string; task: string };

export type Source = { id: string; tag: string; page: number | null; section: string; snippet: string; text?: string };

export type CitedWork = {
  id: string; n: number; verified: boolean; title: string; authors: string[]; year: number | null;
  venue: string | null; url: string | null; pdf_url: string | null; doi?: string | null; source: string;
  citation_count: number | null; influential: boolean | null; why: string; relation: string; summary: string | null;
  contexts?: string[]; intents?: string[]; reference?: string | null; reference_label?: string | null;
};

export type Citations = { id: string; title: string; mode: string; request?: string; items: CitedWork[]; notes: string[] };

export type Concept = { term: string; explanation: string; analogy?: string | null; page?: number | null };
export type ChartData = {
  title: string; kind: "bar" | "line" | string; x_label?: string; y_label?: string;
  series: { name: string; points: { label: string; value: number }[] }[];
};
export type Visual = {
  id: string; title: string; summary: string; mermaid: string; page: number | null; topic?: string;
  concepts: Concept[];
  steps: { title: string; detail: string }[];
  chart: ChartData | null;
};

export type SectionSummary = { section: string; page: number | null; summary: string; key_points: string[] };
export type Summary = {
  id: string; scope: "paper" | "selection"; title: string; tldr: string; problem: string;
  contributions: string[]; method: string; results: string[]; limitations: string[]; who_should_read?: string;
  sections: SectionSummary[];
};

export type Note = { id: string; title: string; page: number | null; markdown: string; quote: string; created_at?: string };

export type PodcastSegment = { speaker: string; text: string };
export type Podcast = { id: string; title: string; minutes: number; hosts?: { name: string; role: string }[]; segments: PodcastSegment[] };

export type PilotState = {
  paper_id?: string | null;
  selection?: string | null;
  current_page?: number | null;
  plan?: PlanStep[];
  step?: PlanStep | null;
  activity?: Activity[];
  sources?: Source[];
  citations?: Citations | null;
  visuals?: Visual[];
  summary?: Summary | null;
  notes?: Note[];
  podcast?: Podcast | null;
};

export const pdfUrl = (paperId: string) => `${API}/papers/${paperId}/pdf`;

async function errorDetail(res: Response, fallback: string) {
  const body = await res.json().catch(() => ({}));
  return (body && (body.detail as string)) || `${fallback} (${res.status})`;
}

export async function uploadPaper(file: File): Promise<PaperSummary> {
  const body = new FormData();
  body.append("file", file);
  const res = await fetch(`${API}/papers`, { method: "POST", body });
  if (!res.ok) throw new Error(await errorDetail(res, "Upload failed"));
  return res.json();
}

/** Upload with progress events (fetch has no upload progress). */
export function uploadPaperWithProgress(file: File, onProgress: (fraction: number) => void): Promise<PaperSummary> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API}/papers`);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onload = () => {
      let body: any = {};
      try { body = JSON.parse(xhr.responseText); } catch { /* not JSON */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as PaperSummary);
      else reject(new Error(body?.detail || `Upload failed (${xhr.status})`));
    };
    xhr.onerror = () => reject(new Error("Network error while uploading. Is the backend running?"));
    const body = new FormData();
    body.append("file", file);
    xhr.send(body);
  });
}

export async function listPapers(): Promise<PaperSummary[]> {
  try {
    const res = await fetch(`${API}/papers`, { cache: "no-store" });
    return res.ok ? res.json() : [];
  } catch {
    return [];
  }
}

export type Health = { status: string; version: string; model: string; offline: boolean; tts: string };

export async function getHealth(): Promise<Health | null> {
  try {
    const res = await fetch(`${API}/health`, { cache: "no-store" });
    return res.ok ? res.json() : null;
  } catch {
    return null;
  }
}

export class TTSUnavailableError extends Error {}

export async function podcastAudio(segments: PodcastSegment[]): Promise<Blob> {
  const res = await fetch(`${API}/podcast/audio`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ segments }),
  });
  if (res.status === 503) throw new TTSUnavailableError(await errorDetail(res, "Text-to-speech is unavailable"));
  if (!res.ok) throw new Error(await errorDetail(res, "Audio generation failed"));
  return res.blob();
}

export async function exportNotesPdf(title: string, markdown: string): Promise<Blob> {
  const res = await fetch(`${API}/notes/pdf`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title, markdown }),
  });
  if (!res.ok) throw new Error(await errorDetail(res, "PDF export failed"));
  return res.blob();
}

export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export async function getPaper(id: string): Promise<PaperSummary | null> {
  try {
    const res = await fetch(`${API}/papers/${encodeURIComponent(id)}`, { cache: "no-store" });
    return res.ok ? res.json() : null;
  } catch {
    return null;
  }
}

export type SavedThread = { thread_id: string; messages: any[]; state: Partial<PilotState> };

/** A paper's saved conversation + artifacts from the backend checkpointer (thread = paper id). */
export async function getThread(id: string): Promise<SavedThread | null> {
  try {
    const res = await fetch(`${API}/threads/${encodeURIComponent(id)}`, { cache: "no-store" });
    return res.ok ? res.json() : null;
  } catch {
    return null;
  }
}
