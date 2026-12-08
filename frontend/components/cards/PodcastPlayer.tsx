"use client";
// Two-host script + on-demand audio. While playing, the current line is estimated
// from word counts (the backend returns one MP3 for the whole episode).
import { useEffect, useMemo, useRef, useState } from "react";
import { Podcast, TTSUnavailableError, podcastAudio } from "@/lib/api";

const HOSTS: Record<string, { initials: string; role: string; cls: string }> = {
  Maya: { initials: "M", role: "Host", cls: "host-a" },
  "Dr. Rao": { initials: "R", role: "Expert", cls: "host-b" },
};

// Audio per episode id survives re-renders and card remounts within the session.
const audioCache = new Map<string, string>();

export function PodcastPlayer({ podcast }: { podcast: Podcast }) {
  const [url, setUrl] = useState<string | null>(audioCache.get(podcast.id) ?? null);
  const [status, setStatus] = useState<"idle" | "loading" | "error" | "unavailable">("idle");
  const [message, setMessage] = useState<string | null>(null);
  const [current, setCurrent] = useState<number | null>(null);
  const [expanded, setExpanded] = useState(false);
  const audio = useRef<HTMLAudioElement>(null);
  const lines = useRef<(HTMLLIElement | null)[]>([]);

  const bounds = useMemo(() => {
    const words = podcast.segments.map((s) => Math.max(1, s.text.split(/\s+/).length));
    const total = words.reduce((a, b) => a + b, 0);
    let acc = 0;
    return words.map((w) => {
      const start = acc / total;
      acc += w;
      return [start, acc / total] as const;
    });
  }, [podcast.segments]);

  const generate = async () => {
    setStatus("loading");
    setMessage(null);
    try {
      const blob = await podcastAudio(podcast.segments);
      const u = URL.createObjectURL(blob);
      audioCache.set(podcast.id, u);
      setUrl(u);
      setStatus("idle");
      setExpanded(true);
      requestAnimationFrame(() => audio.current?.play().catch(() => {}));
    } catch (e) {
      if (e instanceof TTSUnavailableError) {
        setStatus("unavailable");
        setMessage("Audio isn’t available on this server right now, but the full script is below.");
      } else {
        setStatus("error");
        setMessage((e as Error).message);
      }
    }
  };

  useEffect(() => {
    const el = audio.current;
    if (!el) return;
    const onTime = () => {
      if (!el.duration || !isFinite(el.duration)) return;
      const f = el.currentTime / el.duration;
      const i = bounds.findIndex(([a, b]) => f >= a && f < b);
      setCurrent(el.paused && el.currentTime === 0 ? null : i);
    };
    el.addEventListener("timeupdate", onTime);
    el.addEventListener("ended", () => setCurrent(null));
    return () => el.removeEventListener("timeupdate", onTime);
  }, [url, bounds]);

  useEffect(() => {
    if (current == null) return;
    lines.current[current]?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [current]);

  const seek = (i: number) => {
    const el = audio.current;
    if (!el || !el.duration || !isFinite(el.duration)) return;
    el.currentTime = bounds[i][0] * el.duration + 0.05;
    el.play().catch(() => {});
  };

  const segments = expanded ? podcast.segments : podcast.segments.slice(0, 4);

  return (
    <div className="podcast">
      <div className="pod-head">
        <div className="pod-hosts">
          {Object.entries(HOSTS).map(([name, h]) => (
            <span key={name} className="pod-host">
              <span className={`avatar ${h.cls}`}>{h.initials}</span>
              <span><strong>{name}</strong> <span className="muted">· {h.role}</span></span>
            </span>
          ))}
        </div>
        <span className="muted small">~{podcast.minutes} min · {podcast.segments.length} lines</span>
      </div>

      {url ? (
        <div className="pod-player">
          <audio ref={audio} src={url} controls preload="auto" />
          <a className="button-like" href={url} download={`${podcast.title.replace(/[^\w-]+/g, "-").toLowerCase()}.mp3`}>Download MP3</a>
        </div>
      ) : (
        <button className="primary pod-generate" onClick={generate} disabled={status === "loading"}>
          {status === "loading" ? (
            <><span className="spinner small light" /> Recording the episode…</>
          ) : (
            <>▶ Generate audio</>
          )}
        </button>
      )}
      {status === "loading" && <p className="muted small">Synthesizing two voices; this takes 10–30 seconds.</p>}
      {message && <p className={`pod-message ${status}`}>{message}</p>}

      <ol className="script">
        {segments.map((s, i) => {
          const h = HOSTS[s.speaker] || { initials: s.speaker[0], role: "", cls: "host-a" };
          return (
            <li key={i} ref={(el) => { lines.current[i] = el; }} className={`line ${current === i ? "speaking" : ""} ${url ? "seekable" : ""}`} onClick={() => url && seek(i)}>
              <span className={`avatar small ${h.cls}`}>{h.initials}</span>
              <div>
                <div className="line-speaker">{s.speaker}</div>
                <p>{s.text}</p>
              </div>
            </li>
          );
        })}
      </ol>
      {podcast.segments.length > 4 && (
        <button className="link more" onClick={() => setExpanded((e) => !e)}>
          {expanded ? "Show less" : `Show the full script (${podcast.segments.length} lines)`}
        </button>
      )}
    </div>
  );
}
