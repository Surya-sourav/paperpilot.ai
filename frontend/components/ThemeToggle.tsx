"use client";
import { useEffect, useState } from "react";

// The initial theme is applied by the inline script in app/layout.tsx (no flash).
export function ThemeToggle() {
  const [dark, setDark] = useState<boolean | null>(null);
  useEffect(() => setDark(document.documentElement.classList.contains("dark")), []);
  const toggle = () => {
    const next = !document.documentElement.classList.contains("dark");
    document.documentElement.classList.toggle("dark", next);
    document.documentElement.style.colorScheme = next ? "dark" : "light";
    try {
      localStorage.setItem("pp-theme", next ? "dark" : "light");
    } catch {
      /* private mode */
    }
    setDark(next);
    window.dispatchEvent(new Event("pp-theme"));
  };
  return (
    <button className="icon-btn" onClick={toggle} title="Toggle light / dark" aria-label="Toggle theme">
      {dark ? "☀︎" : "☾"}
    </button>
  );
}

/** Re-renders when the theme changes (for mermaid / charts). */
export function useIsDark() {
  const [dark, setDark] = useState(false);
  useEffect(() => {
    const read = () => setDark(document.documentElement.classList.contains("dark"));
    read();
    window.addEventListener("pp-theme", read);
    return () => window.removeEventListener("pp-theme", read);
  }, []);
  return dark;
}
