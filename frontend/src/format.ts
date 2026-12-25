import type { RunStatus, Verdict } from "./types";

export const STATUS: Record<RunStatus, string> = {
  queued: "Waiting to start",
  running: "Working",
  done: "Finished",
  failed: "Stopped by a problem",
  cancelled: "Stopped",
  interrupted: "Interrupted",
};

export const VERDICT: Record<Verdict, { mark: string; label: string }> = {
  supported: { mark: "✓", label: "Supported" },
  partly: { mark: "≈", label: "Narrowed to fit the source" },
  unsupported: { mark: "✕", label: "Not supported" },
  contradicted: { mark: "✕", label: "Contradicted" },
};

const day = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" });
const time = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
export const formatDay = (iso: string) => day.format(new Date(iso));
export const formatTime = (iso: string) => time.format(new Date(iso));

export function formatDuration(from: string, to: number): string {
  const seconds = Math.max(0, Math.round((to - Date.parse(from)) / 1000));
  return seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
}

/** Addresses come from the web, so only ordinary links are made clickable. */
export const webLink = (url: string) => (/^https?:\/\//i.test(url) ? url : undefined);
