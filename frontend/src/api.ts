import type { Depth, Run, RunSummary, Setup } from "./types";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, options);
  } catch {
    throw new Error("Can't reach the server. Check that the backend is running.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    // FastAPI sends a list for invalid input and a string for everything else.
    const message = Array.isArray(detail) ? detail[0]?.msg : detail;
    throw new Error(message ?? `The server answered with an error (${response.status}).`);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export const api = {
  setup: () => request<Setup>("/status"),
  runs: () => request<RunSummary[]>("/runs"),
  run: (id: string) => request<Run>(`/runs/${id}`),
  create: (topic: string, depth: Depth) =>
    request<{ id: string }>("/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ topic, depth }),
    }),
  resume: (id: string) => request<void>(`/runs/${id}/resume`, { method: "POST" }),
  stop: (id: string) => request<void>(`/runs/${id}/cancel`, { method: "POST" }),
  remove: (id: string) => request<void>(`/runs/${id}`, { method: "DELETE" }),
  eventsUrl: (id: string) => `/api/runs/${id}/events`,
  downloadUrl: (id: string) => `/api/runs/${id}/report.md`,
};
